from dataclasses import dataclass

from app.application.errors import ContractError
from app.application.ports import ModelPort, ReadTools
from app.application.schemas.internal import JobContext
from app.application.tool_gateway.materials import MaterialReadTools
from app.application.workflows.common import failed_result
from app.entrypoints.worker.materials import execute_workflow_job
from app.infrastructure.db.repositories.assessment_processing import PostgresAssessmentProcessing
from app.infrastructure.db.repositories.material_jobs import PostgresMaterialJobs


@dataclass(frozen=True)
class AssessmentWorkflowPorts:
    data: PostgresAssessmentProcessing
    publication: PostgresAssessmentProcessing
    checkpoints: PostgresAssessmentProcessing
    model: ModelPort
    tools: ReadTools
    scheduler: None = None


async def execute_assessment_job(
    jobs: PostgresMaterialJobs,
    ctx: JobContext,
    processing: PostgresAssessmentProcessing,
    model: ModelPort,
) -> None:
    try:
        request = await processing.workflow_request(ctx)
    except ContractError as error:
        await jobs.finish_failed(ctx, failed_result("load_scope", error))
        return
    ports = AssessmentWorkflowPorts(
        processing, processing, processing, model, MaterialReadTools(ctx, jobs, processing.embedder)
    )
    await execute_workflow_job(jobs, ctx, request, ports)
