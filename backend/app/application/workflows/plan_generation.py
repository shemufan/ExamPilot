from functools import partial
from typing import TypedDict

from langgraph.runtime import Runtime

from app.application.agents import generate_plan
from app.application.agents.common import JobBoundModelPort
from app.application.agents.planning import ReplanningModelPort
from app.application.agents.planning.batches import (
    initial_plan_batches,
    merge_initial_batches,
    should_batch_initial_plan,
)
from app.application.agents.planning.incremental import merge_replan, review_additions, uncovered
from app.application.agents.planning.sessions import study_sessions
from app.application.agents.planning.validation import validate_batch_coverage, validate_scope
from app.application.agents.planning.validation import validate_output as validate_plan_output
from app.application.schemas.agent import PlanningInput, PlanningOutput
from app.application.schemas.internal import (
    InitialPlanWorkflowRequest,
    PlanDraftResult,
    ReplanWorkflowRequest,
)
from app.domain.scheduling.schemas import ScheduleInput, ScheduleResult, ValidationResult

from .capabilities import ReplanningSnapshot, ReplanningSnapshotLoader
from .checkpoints import checkpointed
from .common import WorkflowContext, WorkflowIssue, compile_workflow, strict_dto
from .plan_capacity import has_verified_capacity_gap
from .plan_handoff import check_plan_handoff


class PlanState(TypedDict, total=False):
    request: InitialPlanWorkflowRequest | ReplanWorkflowRequest
    snapshot: PlanningInput
    allowed_new_point_ids: frozenset[str] | None
    output: PlanningOutput
    schedule_input: ScheduleInput
    schedule_result: ScheduleResult
    result: PlanDraftResult


async def load_snapshot(state: PlanState, runtime: Runtime[WorkflowContext]):
    run = runtime.context
    request = state["request"]
    data = run.ports.data
    allowed = None
    if isinstance(request, ReplanWorkflowRequest):
        if not isinstance(data, ReplanningSnapshotLoader):
            raise WorkflowIssue("INTERNAL_ERROR", "重规划快照端口尚未接入。")
        loaded = await data.load_replanning_snapshot(
            run.ctx, request.course_ids, request.base_plan_version_id
        )
        await run.check_job()
        if not isinstance(loaded, ReplanningSnapshot) or not isinstance(
            loaded.allowed_new_knowledge_point_ids, frozenset
        ):
            raise WorkflowIssue("INTERNAL_ERROR", "后端未提供同修订的重规划新增范围。")
        snapshot = loaded.snapshot
        allowed = loaded.allowed_new_knowledge_point_ids
    else:
        snapshot = await data.load_planning_input(
            run.ctx, request.course_ids, request.base_plan_version_id, request.mode
        )
        await run.check_job()

    snapshot = strict_dto(snapshot, PlanningInput)
    if (
        snapshot.input_revision != run.ctx.input_revision
        or snapshot.mode != request.mode
        or snapshot.base_plan_version_id != request.base_plan_version_id
        or {course.course_id for course in snapshot.courses} != set(request.course_ids)
    ):
        raise WorkflowIssue("INPUT_CHANGED", "规划快照版本、修订或课程范围与任务不一致。")
    return {"snapshot": snapshot, "allowed_new_point_ids": allowed}


async def generate_tasks(state: PlanState, runtime: Runtime[WorkflowContext]):
    run = runtime.context
    allowed = state["allowed_new_point_ids"]
    snapshot = state["snapshot"]
    if allowed is not None:
        operation = partial(_incremental_replan, run, snapshot, allowed)
    elif should_batch_initial_plan(snapshot):
        operation = partial(_generate_in_batches, run, snapshot)
    else:
        model = JobBoundModelPort(run.ctx, run.ports.model)
        operation = partial(generate_plan, snapshot, run.ports.tools, model)
    output = await checkpointed(
        run,
        "generate_tasks",
        {
            "snapshot": snapshot.model_dump(mode="json"),
            "incremental": allowed is not None,
            "allowed_new_point_ids": None if allowed is None else sorted(allowed),
        },
        operation=operation,
        validate=partial(strict_dto, expected=PlanningOutput),
        validate_restored=partial(_check_planning_output, snapshot=snapshot, allowed=allowed),
    )
    return {"output": output}


async def _incremental_replan(
    run: WorkflowContext, snapshot: PlanningInput, allowed: frozenset[str]
) -> PlanningOutput:
    scope = validate_scope(snapshot, allowed_new_points=allowed)
    ids = uncovered(snapshot, scope)
    if not ids:
        return merge_replan(snapshot, scope, [])
    additions = review_additions(snapshot, scope, ids)
    if additions is None:
        delta = snapshot.model_copy(
            update={
                "remaining_tasks": [],
                "completed_tasks": [],
                "confirmed_dependencies": [],
                "excluded_task_keys": [],
                "required_knowledge_point_ids": ids,
            }
        )
        additions = (await _generate_in_batches(run, delta)).tasks
    return merge_replan(snapshot, scope, additions)


async def _generate_in_batches(run: WorkflowContext, snapshot: PlanningInput) -> PlanningOutput:
    results = []
    for number, batch in enumerate(initial_plan_batches(snapshot), 1):
        model: JobBoundModelPort
        if snapshot.mode == "replan":
            model = ReplanningModelPort(run.ctx, run.ports.model, frozenset(batch.point_ids))
        else:
            model = JobBoundModelPort(run.ctx, run.ports.model)
        output = await checkpointed(
            run,
            "generate_tasks",
            {
                "initial_batch_version": 2,
                "number": number,
                "snapshot": batch.snapshot.model_dump(mode="json"),
                "original_point_ids": batch.point_ids,
            },
            operation=partial(
                generate_plan, batch.snapshot, run.ports.tools, model, repair_batch=True
            ),
            validate=partial(strict_dto, expected=PlanningOutput),
            validate_restored=partial(
                _check_planning_output, snapshot=batch.snapshot, allowed=None, batch=True
            ),
        )
        results.append((batch, output))
    return merge_initial_batches(snapshot, results)


def _check_planning_output(
    output: PlanningOutput,
    snapshot: PlanningInput,
    allowed: frozenset[str] | None,
    *,
    batch: bool = False,
) -> None:
    scope = validate_scope(snapshot, allowed_new_points=allowed)
    validate_plan_output(snapshot, scope, output)
    if batch or should_batch_initial_plan(snapshot):
        validate_batch_coverage(output)


async def validate_tasks(state: PlanState, runtime: Runtime[WorkflowContext]):
    run = runtime.context
    snapshot, output = state["snapshot"], state["output"]
    output = study_sessions(snapshot, output)
    scope = validate_scope(snapshot, allowed_new_points=state["allowed_new_point_ids"])
    validate_plan_output(snapshot, scope, output)
    result = await run.ports.data.normalize_plan(
        run.ctx, snapshot.model_copy(deep=True), output.model_copy(deep=True)
    )
    await run.check_job()
    schedule_input = strict_dto(result, ScheduleInput)
    check_plan_handoff(snapshot, output, schedule_input)
    return {"schedule_input": schedule_input}


def _check_schedule_result(
    schedule_input: ScheduleInput, result: ScheduleResult, validation: ValidationResult
) -> None:
    task_keys = {task.task_key for task in schedule_input.tasks}
    placed = {item.task_key for item in result.scheduled_tasks}
    unscheduled = {item.task_key for item in result.unscheduled_tasks}
    if placed & unscheduled or placed | unscheduled != task_keys:
        raise WorkflowIssue("INTERNAL_ERROR", "排程结果有未知、重复或丢失的任务。")

    missed_required = {task.task_key for task in schedule_input.tasks if task.required} - placed
    if result.feasibility == "feasible":
        if missed_required or not validation.valid:
            raise WorkflowIssue("INTERNAL_ERROR", "可行排程缺少必做任务或未通过独立校验。")
        return

    # Only missing required work is expected from independently validating legal partial placements.
    validator_missing = {
        task_key
        for violation in validation.violations
        if violation.code == "MISSING_REQUIRED_TASK"
        for task_key in violation.task_keys
    }
    if (
        not missed_required
        or validator_missing != missed_required
        or any(violation.code != "MISSING_REQUIRED_TASK" for violation in validation.violations)
    ):
        raise WorkflowIssue("INTERNAL_ERROR", "部分排程与独立校验的必做缺失或硬约束结论不一致。")
    for violation in result.violations:
        keys = set(violation.task_keys)
        allowed = missed_required if violation.code == "MISSING_REQUIRED_TASK" else unscheduled
        if not keys or not keys <= allowed:
            raise WorkflowIssue("INTERNAL_ERROR", "排程结果中的冲突与未安排任务不一致。")


async def schedule(state: PlanState, runtime: Runtime[WorkflowContext]):
    run = runtime.context
    schedule_input = state["schedule_input"]
    result = strict_dto(
        run.ports.scheduler.schedule_tasks(schedule_input.model_copy(deep=True)), ScheduleResult
    )
    await run.check_job()
    validation = strict_dto(
        run.ports.scheduler.validate_schedule(
            schedule_input.model_copy(deep=True),
            [task.model_copy(deep=True) for task in result.scheduled_tasks],
        ),
        ValidationResult,
    )
    await run.check_job()
    _check_schedule_result(schedule_input, result, validation)
    if result.feasibility == "proven_insufficient" and not has_verified_capacity_gap(
        schedule_input, result.gap_minutes
    ):
        result = result.model_copy(update={"feasibility": "not_found", "gap_minutes": None})
    return {"schedule_result": result}


async def save_draft(state: PlanState, runtime: Runtime[WorkflowContext]):
    run = runtime.context
    output = state["output"]
    result = await run.ports.publication.save_plan_draft(
        run.ctx,
        state["schedule_input"],
        state["schedule_result"],
        output.adjustment_reason,
        strategy_summary=output.strategy_summary,
        thinking_steps=output.thinking_steps,
    )
    return {"result": strict_dto(result, PlanDraftResult)}


plan_graph = compile_workflow(
    PlanState,
    (
        ("load_snapshot", load_snapshot),
        ("generate_tasks", generate_tasks),
        ("validate_tasks", validate_tasks),
        ("schedule", schedule),
        ("save_draft", save_draft),
    ),
)
