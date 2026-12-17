from collections.abc import Iterable
from dataclasses import dataclass

from pydantic import ValidationError
from pydantic_core import PydanticSerializationError

from app.application.agents.common.validation import has_undeclared_fields
from app.application.errors import ContractError
from app.application.schemas.agent import PlanningInput, PlanningOutput
from app.application.schemas.agent.common import KnowledgeRef, RemainingTask
from app.application.schemas.agent.planning import TaskCandidate

from .dependencies import confirmed_predecessors, validate_candidate_dependencies


@dataclass(frozen=True)
class PlanningScope:
    points: dict[str, KnowledgeRef]
    new_task_point_ids: frozenset[str]
    remaining: dict[str, RemainingTask]
    completed_keys: set[str]
    stable_keys: set[str]
    predecessors: dict[str, set[str]]


def validate_input(value: PlanningInput) -> PlanningInput:
    if type(value) is PlanningInput:
        try:
            payload = value.model_dump_json(warnings="error")
            if not has_undeclared_fields(value):
                return PlanningInput.model_validate_json(payload, strict=True)
        except (ValidationError, PydanticSerializationError):
            pass
    raise ContractError("INVALID_INPUT", "学习规划快照不符合输入契约。")


def validate_scope(
    snapshot: PlanningInput, *, allowed_new_points: frozenset[str] | None
) -> PlanningScope:
    if snapshot.mode == "initial" and snapshot.excluded_task_keys:
        raise ContractError("INVALID_INPUT", "初次规划不能包含已排除的旧任务。")
    if any(item.basis == "unknown" and item.sample_count != 0 for item in snapshot.mastery):
        raise ContractError("INVALID_INPUT", "未知掌握度的样本数必须为零。")

    points = {
        point.knowledge_point_id: point
        for course in snapshot.courses
        for point in course.knowledge_points
    }
    excluded = set(snapshot.excluded_task_keys)
    remaining = {
        task.task_key: task for task in snapshot.remaining_tasks if task.task_key not in excluded
    }
    completed_keys = {task.task_key for task in snapshot.completed_tasks} - excluded
    for task in remaining.values():
        _validate_task_scope(task, points, error_code="INVALID_INPUT")
        if task.kind == "optional_diagnostic" and any(
            not points[key].source_chunk_ids for key in task.knowledge_point_ids
        ):
            raise ContractError("INVALID_INPUT", "旧可选诊断缺少出题依据，需要上游确认处置。")

    predecessors = confirmed_predecessors(
        remaining, completed_keys, snapshot.confirmed_dependencies
    )
    new_task_points = {
        key for key, point in points.items() if point.source_chunk_ids or point.origin == "manual"
    }
    if allowed_new_points is not None:
        if not allowed_new_points <= points.keys():
            raise ContractError("INVALID_INPUT", "后端确认的新增任务范围超出规划快照。")
        new_task_points.intersection_update(allowed_new_points)
    # This is the outstanding coverage list supplied by the backend after verified completions.
    required = set(snapshot.required_knowledge_point_ids)
    supported = new_task_points | _covered_required_points(remaining.values())
    if required - supported or (not new_task_points and not remaining):
        raise ContractError("INSUFFICIENT_EVIDENCE", "规划范围缺少可支撑待复习工作的依据。")

    stable_keys = remaining.keys() | completed_keys | excluded
    return PlanningScope(
        points, frozenset(new_task_points), remaining, completed_keys, stable_keys, predecessors
    )


def validate_output(snapshot: PlanningInput, scope: PlanningScope, output: PlanningOutput) -> None:
    if not output.tasks:
        raise ContractError("MODEL_OUTPUT_INVALID", "空任务候选缺少全范围完成的权威确认。")
    if (snapshot.mode == "initial") != (output.adjustment_reason is None):
        raise ContractError("MODEL_OUTPUT_INVALID", "调整理由不符合规划模式。")

    existing = {
        task.existing_task_key for task in output.tasks if task.existing_task_key is not None
    }
    if existing != scope.remaining.keys():
        raise ContractError("MODEL_OUTPUT_INVALID", "生成候选未保留应保留的旧任务身份。")

    tasks = {task.local_key: task for task in output.tasks}
    if tasks.keys() & scope.stable_keys:
        raise ContractError("MODEL_OUTPUT_INVALID", "候选局部任务键与已有稳定任务键冲突。")

    for task in output.tasks:
        _validate_task_scope(task, scope.points, error_code="MODEL_OUTPUT_INVALID")
        if task.existing_task_key is not None:
            _validate_preserved_task(task, scope.remaining[task.existing_task_key])
        else:
            _validate_new_task(task, scope)

    required = set(snapshot.required_knowledge_point_ids)
    missing = required - _covered_required_points(output.tasks)
    if missing:
        raise ContractError(
            "MODEL_OUTPUT_INVALID",
            "生成候选遗漏了仍需覆盖的必需知识点。",
            details={
                "reason": "planning_missing_coverage",
                "expected": len(required),
                "actual": len(required) - len(missing),
            },
        )
    validate_candidate_dependencies(tasks, scope.completed_keys, scope.predecessors)


def validate_batch_coverage(output: PlanningOutput) -> None:
    refs = [key for task in output.tasks for key in task.knowledge_point_ids]
    if len(set(refs)) != len(refs):
        raise ContractError("MODEL_OUTPUT_INVALID", "本批知识点被重复安排。")


def _covered_required_points(tasks: Iterable[RemainingTask | TaskCandidate]) -> set[str]:
    return {
        key
        for task in tasks
        if task.required and task.kind in {"review", "practice"}
        for key in task.knowledge_point_ids
    }


def _validate_task_scope(
    task: RemainingTask | TaskCandidate, points: dict[str, KnowledgeRef], *, error_code: str
) -> None:
    if any(key not in points for key in task.knowledge_point_ids):
        raise ContractError(
            error_code, "任务引用了清单以外的知识点。", details={"reason": "planning_unknown_point"}
        )
    if any(points[key].course_id != task.course_id for key in task.knowledge_point_ids):
        raise ContractError(
            error_code,
            "任务的课程与知识点所属课程不一致。",
            details={"reason": "planning_wrong_course"},
        )


def _validate_preserved_task(task: TaskCandidate, original: RemainingTask) -> None:
    if (
        task.course_id != original.course_id
        or set(task.knowledge_point_ids) != set(original.knowledge_point_ids)
        or task.kind != original.kind
        or task.required != original.required
        or task.estimated_minutes != original.remaining_minutes
    ):
        raise ContractError("MODEL_OUTPUT_INVALID", "生成候选改变了旧任务的受保护属性或剩余时长。")


def _validate_new_task(task: TaskCandidate, scope: PlanningScope) -> None:
    if task.kind == "optional_diagnostic":
        raise ContractError("MODEL_OUTPUT_INVALID", "生成候选擅自新增了可选诊断任务。")
    if not scope.new_task_point_ids.issuperset(task.knowledge_point_ids):
        raise ContractError("MODEL_OUTPUT_INVALID", "生成候选包含本次不允许新增的知识点。")
    for key in task.knowledge_point_ids:
        if not scope.points[key].source_chunk_ids and task.kind != "review":
            raise ContractError(
                "MODEL_OUTPUT_INVALID", "新增任务缺少相应的课程来源或手动复习依据。"
            )
