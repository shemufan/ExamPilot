from dataclasses import dataclass

from app.application.errors import ContractError
from app.application.ports import ModelPort, ReadTools
from app.application.schemas.internal import JobContext
from app.application.tool_gateway.materials import MaterialReadTools
from app.application.workflows.common import failed_result
from app.entrypoints.worker.materials import execute_workflow_job
from app.infrastructure.db.repositories.course_question_processing import (
    PostgresCourseQuestionProcessing,
)
from app.infrastructure.db.repositories.material_jobs import PostgresMaterialJobs


@dataclass(frozen=True)
class QuestionWorkflowPorts:
    data: PostgresCourseQuestionProcessing
    publication: PostgresCourseQuestionProcessing
    checkpoints: PostgresCourseQuestionProcessing
    model: ModelPort
    tools: ReadTools
    scheduler: None = None


async def execute_course_question_job(
    jobs: PostgresMaterialJobs,
    ctx: JobContext,
    processing: PostgresCourseQuestionProcessing,
    model: ModelPort,
) -> None:
    try:
        request = await processing.workflow_request(ctx)
    except ContractError as error:
        await jobs.finish_failed(ctx, failed_result("load_scope", error))
        return
    ports = QuestionWorkflowPorts(
        processing, processing, processing, model, MaterialReadTools(ctx, jobs, processing.embedder)
    )
    await execute_workflow_job(jobs, ctx, request, ports)
