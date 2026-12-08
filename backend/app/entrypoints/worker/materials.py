import asyncio
import logging
from dataclasses import dataclass

from sqlalchemy.exc import InterfaceError, OperationalError

from app.application.ports import ModelPort, ReadTools
from app.application.ports.contracts import WorkflowPorts
from app.application.schemas.internal import JobContext, MaterialWorkflowRequest, WorkflowRequest
from app.application.tool_gateway.materials import MaterialReadTools
from app.application.workflows.dispatcher import run_workflow
from app.infrastructure.db.repositories.material_jobs import PostgresMaterialJobs
from app.infrastructure.db.repositories.material_processing import PostgresMaterialProcessing

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class MaterialWorkflowPorts:
    data: PostgresMaterialProcessing
    publication: PostgresMaterialProcessing
    checkpoints: PostgresMaterialProcessing
    model: ModelPort
    tools: ReadTools
    scheduler: None = None


async def execute_material_job(
    jobs: PostgresMaterialJobs,
    ctx: JobContext,
    processing: PostgresMaterialProcessing,
    model: ModelPort,
) -> None:
    request = MaterialWorkflowRequest(
        kind="material_processing",
        material_id=ctx.allowed_material_id,
        material_revision=ctx.input_revision,
    )
    ports = MaterialWorkflowPorts(
        processing, processing, processing, model, MaterialReadTools(ctx, jobs, processing.embedder)
    )
    await execute_workflow_job(jobs, ctx, request, ports)


async def execute_workflow_job(
    jobs: PostgresMaterialJobs,
    ctx: JobContext,
    request: WorkflowRequest,
    ports: WorkflowPorts,
) -> None:
    invocation = asyncio.create_task(run_workflow(ctx, request, ports))

    async def maintain_lease() -> None:
        try:
            while not invocation.done():
                await asyncio.sleep(15)
                if not invocation.done() and not await jobs.heartbeat(ctx):
                    invocation.cancel()
        except (InterfaceError, OperationalError):
            invocation.cancel()

    heartbeat = asyncio.create_task(maintain_lease())
    try:
        result = await invocation
        if result.status != "succeeded":
            await jobs.finish_failed(ctx, result)
    except asyncio.CancelledError:
        logger.info("job_stopped job_id=%s generation=%s", ctx.job_id, ctx.generation)
        raise
    finally:
        heartbeat.cancel()
        await asyncio.gather(heartbeat, return_exceptions=True)
