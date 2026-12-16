"""Knowledge extraction from a single batch of course evidence."""

from pydantic import ValidationError
from pydantic_core import PydanticSerializationError

from app.application.agents.common import JobBoundModelPort, generate_typed, require_allowed_refs
from app.application.agents.common.validation import has_undeclared_fields
from app.application.errors import ContractError
from app.application.ports.contracts import ModelPort, ReadTools
from app.application.schemas.agent import KnowledgeInput, KnowledgeOutput
from app.application.schemas.internal import ModelRequest

from .prompts import build_knowledge_messages


async def generate_knowledge(
    input: KnowledgeInput, tools: ReadTools, model: ModelPort
) -> KnowledgeOutput:
    """Extract candidates using only the current batch and its caller-bound model port."""
    batch = _validate_batch(input)
    if not isinstance(model, JobBoundModelPort):
        raise ContractError("INTERNAL_ERROR", "知识提取需要绑定任务上下文的模型端口。")

    ctx = model.ctx
    if (
        ctx.kind != "material_processing"
        or batch.course_id not in ctx.allowed_course_ids
        or (ctx.allowed_material_id is not None and batch.material_id != ctx.allowed_material_id)
    ):
        raise ContractError("INVALID_INPUT", "知识提取批次超出任务范围。")

    allowed_ids = {chunk.chunk_id for chunk in batch.page_chunks}

    def validate_sources(output: KnowledgeOutput) -> None:
        for point in output.knowledge_points:
            require_allowed_refs(point.source_chunk_ids, allowed_ids)

    request = ModelRequest(
        output_schema_name="KnowledgeOutput",
        schema_version=batch.schema_version,
        messages=build_knowledge_messages(batch),
        allowed_tools=[],
        max_output_tokens=16384,
        timeout_seconds=60,
    )
    return await generate_typed(
        model=model,
        ctx=ctx,
        request=request,
        output_type=KnowledgeOutput,
        validate_context=validate_sources,
    )


def _validate_batch(value: KnowledgeInput) -> KnowledgeInput:
    if type(value) is KnowledgeInput:
        try:
            payload = value.model_dump_json(warnings="error")
            if not has_undeclared_fields(value):
                batch = KnowledgeInput.model_validate_json(payload, strict=True)
                if all(chunk.text.strip() for chunk in batch.page_chunks):
                    return batch
        except (ValidationError, PydanticSerializationError):
            pass
    raise ContractError("INVALID_INPUT", "知识提取批次不符合输入契约。")
