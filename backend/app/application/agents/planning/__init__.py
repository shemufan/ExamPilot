"""Generate learning task candidates for initial planning or replanning."""

import logging
from dataclasses import dataclass
from functools import partial

from app.application.agents.common import JobBoundModelPort, generate_typed
from app.application.errors import ContractError
from app.application.ports.contracts import ModelPort, ReadTools
from app.application.schemas.agent import PlanningInput, PlanningOutput
from app.application.schemas.internal import ModelMessage, ModelRequest

from .batches import rebuild_review_batch
from .duration import split_new_tasks
from .prompts import build_planning_messages
from .validation import validate_batch_coverage, validate_input, validate_output, validate_scope

logger = logging.getLogger(__name__)


@dataclass(frozen=True, repr=False)
class ReplanningModelPort(JobBoundModelPort):
    """Carry the backend's allowed additions from the same snapshot revision as the job."""

    allowed_new_knowledge_point_ids: frozenset[str]


async def generate_plan(
    input: PlanningInput,
    tools: ReadTools,
    model: ModelPort,
    *,
    repair_batch: bool = False,
) -> PlanningOutput:
    """Generate and validate candidates from a caller-bound planning snapshot."""
    snapshot = validate_input(input)
    if not isinstance(model, JobBoundModelPort):
        raise ContractError("INTERNAL_ERROR", "学习规划需要绑定任务上下文的模型端口。")

    ctx = model.ctx
    expected_kind = "plan_generation" if snapshot.mode == "initial" else "replan"
    if ctx.kind != expected_kind or any(
        course.course_id not in ctx.allowed_course_ids for course in snapshot.courses
    ):
        raise ContractError("INVALID_INPUT", "学习规划快照超出任务范围。")
    if snapshot.input_revision != ctx.input_revision:
        raise ContractError("INPUT_CHANGED", "学习规划快照修订与任务不一致。")

    allowed_new_points = None
    if snapshot.mode == "replan":
        if not isinstance(model, ReplanningModelPort) or not isinstance(
            model.allowed_new_knowledge_point_ids, frozenset
        ):
            raise ContractError("INTERNAL_ERROR", "重规划需要后端确认的新增任务范围。")
        allowed_new_points = model.allowed_new_knowledge_point_ids

    scope = validate_scope(snapshot, allowed_new_points=allowed_new_points)
    if repair_batch and (
        snapshot.remaining_tasks
        or snapshot.completed_tasks
        or len(snapshot.courses) != 1
        or set(snapshot.required_knowledge_point_ids) != scope.points.keys()
    ):
        raise ContractError("INVALID_INPUT", "批次必须只包含同一门课程的必需知识点。")

    def validate_context(output: PlanningOutput) -> None:
        try:
            validate_output(snapshot, scope, output)
            if repair_batch:
                validate_batch_coverage(output)
        except ContractError as error:
            logger.warning(
                "planning_candidates_rejected rule=%s required_points=%d tasks=%d",
                error.message,
                len(snapshot.required_knowledge_point_ids),
                len(output.tasks),
            )
            raise

    # Large plans must emit every required point plus any preserved task.
    large_scope = len(snapshot.required_knowledge_point_ids) + len(scope.remaining) > 80
    request = ModelRequest(
        output_schema_name="PlanningOutput",
        schema_version=snapshot.schema_version,
        messages=build_planning_messages(snapshot, scope.new_task_point_ids, batch=repair_batch),
        allowed_tools=[],
        max_output_tokens=16384 if large_scope else 8192,
        timeout_seconds=60,
    )
    generate = partial(generate_typed, model=model, ctx=ctx, output_type=PlanningOutput)
    for attempt in range(2):
        try:
            output = await generate(request=request)
        except ContractError as error:
            # Never replace a refusal, transport, permission or budget failure.
            if (
                not repair_batch
                or error.code != "MODEL_OUTPUT_INVALID"
                or error.details.get("reason")
                not in {"planning_truncated", "planning_invalid_structure"}
            ):
                raise
            if snapshot.mode == "replan" and error.details.get("reason") == "planning_truncated":
                # No second generation of the same oversized delta. Rebuild only this
                # validated batch, then apply the normal scope and coverage checks.
                output = rebuild_review_batch(snapshot)
                break
            issue = "输出过长或结构不完整。"
        else:
            try:
                validate_context(output)
                break
            except ContractError as error:
                if not repair_batch or error.code != "MODEL_OUTPUT_INVALID":
                    raise
                issue = error.message
        if attempt == 1:
            output = rebuild_review_batch(snapshot)
            logger.warning(
                "planning_batch_rebuilt strategy=chapter_review required_points=%d tasks=%d",
                len(snapshot.required_knowledge_point_ids),
                len(output.tasks),
            )
            break
        repair = ModelMessage(
            role="user",
            content=(
                f"上一份候选未通过本批规则：{issue}"
                "请重新返回整个批次。逐一核对 required_knowledge_point_ids，"
                "所有必需编号都必须落在 required=true 的任务中；"
                "逐组复制 chapter_groups，每个编号只使用一次，依赖留空。"
            ),
        )
        request = request.model_copy(update={"messages": [*request.messages, repair]})
    result = split_new_tasks(output, snapshot.preferred_task_minutes, scope.stable_keys)
    validate_context(result)
    return result
