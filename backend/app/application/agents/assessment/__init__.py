"""Generate one assessment batch from allocated topics and course evidence."""

from app.application.agents.common import JobBoundModelPort, generate_typed
from app.application.errors import ContractError
from app.application.ports.contracts import ModelPort, ReadTools
from app.application.schemas.agent import AssessmentInput, AssessmentOutput
from app.application.schemas.internal import ModelRequest

from .prompts import build_assessment_messages
from .validation import direct_sources_by_point, validate_batch, validate_questions


async def generate_assessment(
    input: AssessmentInput, tools: ReadTools, model: ModelPort
) -> AssessmentOutput:
    """Generate exactly the allocated questions using the caller-bound model port."""
    batch = validate_batch(input)
    if not isinstance(model, JobBoundModelPort):
        raise ContractError("INTERNAL_ERROR", "测验生成需要绑定任务上下文的模型端口。")

    ctx = model.ctx
    if ctx.kind != "assessment_generation" or batch.course_id not in ctx.allowed_course_ids:
        raise ContractError("INVALID_INPUT", "测验生成批次超出任务范围。")

    evidence_ids = {chunk.chunk_id for chunk in batch.evidence_chunks}
    direct_sources = direct_sources_by_point(batch, evidence_ids)

    def validate_context(output: AssessmentOutput) -> None:
        validate_questions(batch, output, evidence_ids, direct_sources)

    request = ModelRequest(
        output_schema_name="AssessmentOutput",
        schema_version=batch.schema_version,
        messages=build_assessment_messages(batch, direct_sources),
        allowed_tools=[],
        max_output_tokens=16384,
        timeout_seconds=60,
    )
    return await generate_typed(
        model=model,
        ctx=ctx,
        request=request,
        output_type=AssessmentOutput,
        validate_context=validate_context,
    )
