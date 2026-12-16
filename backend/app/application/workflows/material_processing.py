from functools import partial
from typing import TypedDict

from langgraph.runtime import Runtime

from app.application.agents import generate_knowledge
from app.application.agents.common import JobBoundModelPort, require_allowed_refs
from app.application.schemas.agent import KnowledgeInput, KnowledgeOutput
from app.application.schemas.internal import (
    EmbeddedMaterial,
    MaterialResult,
    MaterialWorkflowRequest,
    NormalizedKnowledge,
    ParsedMaterial,
)

from .checkpoints import checkpointed
from .common import WorkflowContext, WorkflowIssue, compile_workflow, strict_dto


class MaterialState(TypedDict, total=False):
    request: MaterialWorkflowRequest
    parsed: ParsedMaterial
    embedded: EmbeddedMaterial
    inputs: list[KnowledgeInput]
    outputs: list[KnowledgeOutput]
    normalized: NormalizedKnowledge
    result: MaterialResult


async def validate(state: MaterialState, runtime: Runtime[WorkflowContext]):
    if state["request"].material_revision != runtime.context.ctx.input_revision:
        raise WorkflowIssue("INPUT_CHANGED", "资料修订与任务捕获的修订不一致。")
    return {}


def _check_revision(value, request: MaterialWorkflowRequest) -> None:
    if (
        value.material_id != request.material_id
        or value.material_revision != request.material_revision
    ):
        raise WorkflowIssue("INPUT_CHANGED", "端口返回的资料或修订与本次任务不一致。")


def _check_parsed(value: object, request: MaterialWorkflowRequest) -> ParsedMaterial:
    parsed = strict_dto(value, ParsedMaterial, error_code="PDF_PARSE_FAILED")
    _check_revision(parsed, request)
    if any(not page.text.strip() for page in parsed.pages):
        raise WorkflowIssue("PDF_PARSE_FAILED", "已解析页面缺少有效正文。")
    return parsed


async def parse_pages(state: MaterialState, runtime: Runtime[WorkflowContext]):
    run = runtime.context
    request = state["request"]
    parsed = await checkpointed(
        run,
        "parse_pages",
        request.model_dump(mode="json"),
        operation=partial(
            run.ports.data.parse_material, run.ctx, request.material_id, request.material_revision
        ),
        validate=partial(_check_parsed, request=request),
        legacy_load=partial(run.ports.data.load_material_pages, run.ctx, request.material_id),
    )
    return {"parsed": parsed}


def _check_embedded(
    value: object, request: MaterialWorkflowRequest, parsed: ParsedMaterial
) -> EmbeddedMaterial:
    embedded = strict_dto(value, EmbeddedMaterial, error_code="EMBEDDING_FAILED")
    _check_revision(embedded, request)
    if not embedded.chunks:
        raise WorkflowIssue("INSUFFICIENT_EVIDENCE", "资料没有可用于知识提取的片段。")
    chunk_ids = {chunk.chunk_id for chunk in embedded.chunks}
    pages = [chunk.page for chunk in embedded.chunks]
    if (
        set(embedded.unparsed_pages) != set(parsed.unparsed_pages)
        or len(set(embedded.unparsed_pages)) != len(embedded.unparsed_pages)
        or not set(pages) <= {page.page for page in parsed.pages}
        or pages != sorted(pages)
        or len(chunk_ids) != len(embedded.chunks)
        or any(
            chunk.material_id != request.material_id or not chunk.text.strip()
            for chunk in embedded.chunks
        )
    ):
        raise WorkflowIssue("EMBEDDING_FAILED", "资料片段、页码或失败页与解析结果不一致。")
    return embedded


async def chunk_embed(state: MaterialState, runtime: Runtime[WorkflowContext]):
    run = runtime.context
    parsed = state["parsed"]
    embedded = await checkpointed(
        run,
        "chunk_embed",
        parsed.model_dump(mode="json"),
        operation=partial(run.ports.data.embed_pages, run.ctx, parsed),
        validate=partial(_check_embedded, request=state["request"], parsed=parsed),
    )
    return {"embedded": embedded}


def _batches(course_id: str, embedded: EmbeddedMaterial) -> list[KnowledgeInput]:
    chunks = embedded.chunks
    # The schema limits chunk count, but a dense scanned page can require
    # far more output than a slide. Keep the original order and every chunk.
    groups = []
    current = []
    characters = 0
    for chunk in chunks:
        if current and (len(current) == 8 or characters + len(chunk.text) > 1800):
            groups.append(current)
            current = []
            characters = 0
        current.append(chunk)
        characters += len(chunk.text)
    if current:
        groups.append(current)
    return [
        KnowledgeInput(
            schema_version="1.0",
            course_id=course_id,
            material_id=embedded.material_id,
            material_revision=embedded.material_revision,
            batch_index=index,
            batch_count=len(groups),
            page_chunks=group,
        )
        for index, group in enumerate(groups)
    ]


async def extract_knowledge(state: MaterialState, runtime: Runtime[WorkflowContext]):
    run = runtime.context
    batches = _batches(run.ctx.allowed_course_ids[0], state["embedded"])
    model = JobBoundModelPort(run.ctx, run.ports.model)
    outputs = []
    for batch in batches:
        output = await checkpointed(
            run,
            "extract_knowledge",
            batch.model_dump(mode="json"),
            operation=partial(generate_knowledge, batch, run.ports.tools, model),
            validate=partial(strict_dto, expected=KnowledgeOutput),
            validate_restored=partial(_check_knowledge_sources, batch=batch),
        )
        outputs.append(output)
    if not any(output.knowledge_points for output in outputs):
        raise WorkflowIssue("INSUFFICIENT_EVIDENCE", "全部批次均无有效知识点。")
    return {"inputs": batches, "outputs": outputs}


def _check_knowledge_sources(output: KnowledgeOutput, batch: KnowledgeInput) -> None:
    allowed = {chunk.chunk_id for chunk in batch.page_chunks}
    for point in output.knowledge_points:
        require_allowed_refs(point.source_chunk_ids, allowed)


async def validate_sources(state: MaterialState, runtime: Runtime[WorkflowContext]):
    run = runtime.context
    normalized = await run.ports.data.normalize_knowledge(
        run.ctx, state["inputs"], state["outputs"]
    )
    await run.check_job()
    normalized = strict_dto(normalized, NormalizedKnowledge)
    _check_revision(normalized, state["request"])
    if not normalized.knowledge_points:
        raise WorkflowIssue("INSUFFICIENT_EVIDENCE", "归并结果没有可发布的知识点。")
    return {"normalized": normalized}


async def publish(state: MaterialState, runtime: Runtime[WorkflowContext]):
    run = runtime.context
    result = await run.ports.publication.publish_material_result(run.ctx, state["normalized"])
    result = strict_dto(result, MaterialResult)
    if result.material_id != state["request"].material_id or sorted(
        result.unparsed_pages
    ) != sorted(state["parsed"].unparsed_pages):
        raise WorkflowIssue("INTERNAL_ERROR", "资料发布回执与任务资料或失败页不一致。")
    return {"result": result}


material_graph = compile_workflow(
    MaterialState,
    (
        ("validate", validate),
        ("parse_pages", parse_pages),
        ("chunk_embed", chunk_embed),
        ("extract_knowledge", extract_knowledge),
        ("validate_sources", validate_sources),
        ("publish", publish),
    ),
)
