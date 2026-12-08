from collections.abc import Callable
from dataclasses import dataclass

from app.application.errors import ContractError
from app.application.ports import ModelPort, ReadTools
from app.application.schemas.agent import PlanningOutput
from app.application.schemas.internal import JobContext, ReplanWorkflowRequest
from app.application.tool_gateway.materials import MaterialReadTools
from app.application.workflows.common import failed_result
from app.domain.scheduling import schedule_tasks, validate_schedule
from app.domain.scheduling.schemas import Placement, ScheduleInput, ScheduleResult, ValidationResult
from app.entrypoints.worker.materials import execute_workflow_job
from app.infrastructure.db.repositories.material_jobs import PostgresMaterialJobs
from app.infrastructure.db.repositories.plan_processing import PostgresPlanProcessing
from app.infrastructure.storage.material_embedding import LocalMaterialEmbedding


@dataclass(frozen=True)
class PlanScheduler:
    schedule_tasks: Callable[[ScheduleInput], ScheduleResult] = schedule_tasks
    validate_schedule: Callable[[ScheduleInput, list[Placement]], ValidationResult] = (
        validate_schedule
    )


@dataclass(frozen=True)
class PlanWorkflowPorts:
    data: PostgresPlanProcessing
    publication: PostgresPlanProcessing
    checkpoints: PostgresPlanProcessing
    model: ModelPort
    tools: ReadTools
    scheduler: PlanScheduler


async def execute_plan_job(
    jobs: PostgresMaterialJobs,
    ctx: JobContext,
    processing: PostgresPlanProcessing,
    model: ModelPort,
    embedder: LocalMaterialEmbedding,
) -> None:
    try:
        request = await processing.workflow_request(ctx)
        if isinstance(request, ReplanWorkflowRequest):
            loaded = await processing.load_replanning_snapshot(
                ctx, request.course_ids, request.base_plan_version_id
            )
            snapshot = loaded.snapshot
            if not snapshot.required_knowledge_point_ids and not snapshot.remaining_tasks:
                # The authoritative snapshot already proves there is no pending work.
                output = PlanningOutput(
                    schema_version="1.0",
                    tasks=[],
                    adjustment_reason="待复习工作已完成或已移除。",
                )
                data = await processing.normalize_plan(ctx, snapshot, output)
                await processing.save_plan_draft(
                    ctx, data, schedule_tasks(data), output.adjustment_reason
                )
                return
    except ContractError as error:
        await jobs.finish_failed(ctx, failed_result("load_snapshot", error))
        return
    tools = MaterialReadTools(ctx, jobs, embedder)
    ports = PlanWorkflowPorts(processing, processing, processing, model, tools, PlanScheduler())
    await execute_workflow_job(jobs, ctx, request, ports)
