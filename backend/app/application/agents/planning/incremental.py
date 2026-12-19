"""Keep authoritative task identities outside of the model's output budget."""

from itertools import count

from app.application.errors import ContractError
from app.application.schemas.agent import PlanningInput, PlanningOutput
from app.application.schemas.agent.planning import TaskCandidate

from .validation import PlanningScope, validate_output


def uncovered(snapshot: PlanningInput, scope: PlanningScope) -> list[str]:
    inherited = {
        key
        for task in scope.remaining.values()
        if task.required and task.kind in {"review", "practice"}
        for key in task.knowledge_point_ids
    }
    return [key for key in snapshot.required_knowledge_point_ids if key not in inherited]


def review_additions(
    snapshot: PlanningInput, scope: PlanningScope, ids: list[str]
) -> list[TaskCandidate] | None:
    # The progress panel requests a short recall. Only use authoritative eligible IDs,
    # never create work from a title or an instruction alone.
    instruction = (snapshot.user_instruction or "").partition("\n")[0]
    if not any(
        instruction
        == (
            f"根据最新测验，为「{scope.points[key].title}」补充一次间隔巩固，"
            "保留已完成进度和未完成任务。"
        )
        for key in ids
    ):
        return None
    scores = {m.knowledge_point_id: m.score for m in snapshot.mastery}
    priorities = {c.course_id: c.priority for c in snapshot.courses}
    tasks = []
    for i, key in enumerate(ids):
        point = scope.points[key]
        tested = scores.get(key) is not None
        tasks.append(
            TaskCandidate(
                local_key=f"recall_{i}",
                existing_task_key=None,
                course_id=point.course_id,
                knowledge_point_ids=[key],
                title=("间隔巩固：" if tested else "复习：") + point.title[:112],
                kind="review",
                estimated_minutes=10 if tested else snapshot.preferred_task_minutes,
                priority=priorities[point.course_id],
                reason="结合测验结果，先独立回忆再核对错题。"
                if tested
                else "补充尚未覆盖的必复习知识点。",
                dependency_keys=[],
                required=True,
            )
        )
    return tasks


def merge_replan(
    snapshot: PlanningInput, scope: PlanningScope, additions: list[TaskCandidate]
) -> PlanningOutput:
    if len(scope.remaining) + len(additions) > 200:
        raise ContractError(
            "MODEL_OUTPUT_INVALID",
            "保留与新增任务合计超过 200 项。",
            details={"reason": "planning_too_many_tasks"},
        )
    keys = (f"rp_{i}" for i in count(1) if f"rp_{i}" not in scope.stable_keys)
    old = {key: next(keys) for key in scope.remaining}
    tasks = [
        TaskCandidate(
            local_key=old[key],
            existing_task_key=key,
            course_id=t.course_id,
            knowledge_point_ids=t.knowledge_point_ids,
            title=t.title,
            kind=t.kind,
            estimated_minutes=t.remaining_minutes,
            priority=t.priority,
            reason=t.reason,
            dependency_keys=[old.get(dep, dep) for dep in sorted(scope.predecessors[key])],
            required=t.required,
        )
        for key, t in scope.remaining.items()
    ]
    # New task keys have an independent namespace, including for dependencies.
    new = {t.local_key: next(keys) for t in additions}
    tasks.extend(
        t.model_copy(
            update={
                "local_key": new[t.local_key],
                "dependency_keys": [new[dep] for dep in t.dependency_keys],
            }
        )
        for t in additions
    )
    reason = (
        f"保留 {len(scope.completed_keys)} 项完成记录和 {len(old)} 项未完成任务，"
        f"新增 {len(additions)} 项任务，按剩余学习时间重新排程。"
    )
    output = PlanningOutput(
        schema_version="1.0", tasks=tasks, adjustment_reason=reason, strategy_summary=reason
    )
    validate_output(snapshot, scope, output)
    return output
