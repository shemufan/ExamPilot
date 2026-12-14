"""Generate learning task candidates for initial planning or replanning."""

from dataclasses import dataclass

from app.application.agents.common import JobBoundModelPort, generate_typed
from app.application.errors import ContractError
from app.application.ports.contracts import ModelPort, ReadTools
from app.application.schemas.agent import PlanningInput, PlanningOutput
from app.application.schemas.internal import ModelRequest

from .duration import split_new_tasks
from .prompts import build_planning_messages
from .validation import validate_input, validate_output, validate_scope


@dataclass(frozen=True, repr=False)
class ReplanningModelPort(JobBoundModelPort):
    """Carry the backend's allowed additions from the same snapshot revision as the job."""

    allowed_new_knowledge_point_ids: frozenset[str]


async def generate_plan(input: PlanningInput, tools: ReadTools, model: ModelPort) -> PlanningOutput:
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

    def validate_context(output: PlanningOutput) -> None:
        validate_output(snapshot, scope, output)

    request = ModelRequest(
        output_schema_name="PlanningOutput",
        schema_version=snapshot.schema_version,
        messages=build_planning_messages(snapshot, scope.new_task_point_ids),
        allowed_tools=[],
        max_output_tokens=8192,
    )
    output = await generate_typed(
        model=model,
        ctx=ctx,
        request=request,
        output_type=PlanningOutput,
        validate_context=validate_context,
    )
    result = split_new_tasks(output, snapshot.preferred_task_minutes, scope.stable_keys)
    validate_context(result)
    return result
