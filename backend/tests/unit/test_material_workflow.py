import asyncio
import json

import pytest
from backend.tests.fakes.workflow_ports import (
    FakeCheckpointStore,
    FakeWorkflowPorts,
    SequenceModel,
    checkpoint_port,
    job_context,
    model_response,
)

from app.application.ports import ContractError
from app.application.schemas.agent import KnowledgeOutput
from app.application.schemas.agent.common import EvidenceChunk
from app.application.schemas.agent.knowledge import KnowledgeCandidate
from app.application.schemas.internal import (
    EmbeddedMaterial,
    MaterialResult,
    MaterialWorkflowRequest,
    NormalizedKnowledge,
    NormalizedPoint,
    ParsedMaterial,
    ParsedPage,
    WorkflowFailed,
    WorkflowSucceeded,
)
from app.application.workflows.dispatcher import run_workflow
from app.application.workflows.material_processing import _batches


def material_setup(count=18):
    ctx = job_context("material_processing")
    request = MaterialWorkflowRequest(
        kind="material_processing", material_id="material_01", material_revision=1
    )
    parsed = ParsedMaterial(
        material_id="material_01",
        material_revision=1,
        page_count=3,
        pages=[ParsedPage(page=1, text="进程调度"), ParsedPage(page=2, text="就绪队列")],
        unparsed_pages=[3],
    )
    chunks = [
        EvidenceChunk(
            chunk_id=f"chunk_{count - index}",
            material_id=request.material_id,
            page=1 if index < 9 else 2,
            text="轮转调度使用时间片。",
        )
        for index in range(count)
    ]
    ports = FakeWorkflowPorts()
    ports.data.parse_material.return_value = parsed
    ports.data.embed_pages.return_value = EmbeddedMaterial(
        material_id=request.material_id,
        material_revision=1,
        chunks=chunks,
        unparsed_pages=[3],
    )
    ports.data.normalize_knowledge.return_value = NormalizedKnowledge(
        material_id=request.material_id,
        material_revision=1,
        knowledge_points=[
            NormalizedPoint(
                knowledge_point_id="point_01",
                title="轮转调度",
                chapter="调度",
                description="使用固定时间片。",
                source_chunk_ids=[chunks[-1].chunk_id],
            )
        ],
    )
    ports.publication.publish_material_result.return_value = MaterialResult(
        type="material", material_id=request.material_id, unparsed_pages=[3]
    )
    return ctx, request, ports, chunks


def knowledge_output(source=None):
    points = (
        []
        if source is None
        else [
            KnowledgeCandidate(
                local_key="k1",
                title="轮转调度",
                chapter="调度",
                description="使用固定时间片。",
                source_chunk_ids=[source],
            )
        ]
    )
    return KnowledgeOutput(schema_version="1.0", knowledge_points=points)


@pytest.mark.parametrize("count", [1, 18])
def test_material_graph_uses_ordered_batches_and_keeps_unparsed_pages(count):
    ctx, request, ports, chunks = material_setup(count)
    sizes = [1] if count == 1 else [8, 8, 2]
    outputs = [knowledge_output()] * (len(sizes) - 1) + [knowledge_output(chunks[-1].chunk_id)]
    ports.model = SequenceModel([model_response(output) for output in outputs])

    result = asyncio.run(run_workflow(ctx, request, ports))

    assert isinstance(result, WorkflowSucceeded)
    assert result.result == MaterialResult(
        type="material", material_id="material_01", unparsed_pages=[3]
    )
    (_, batches, actual_outputs), _ = ports.data.normalize_knowledge.await_args
    assert [len(batch.page_chunks) for batch in batches] == sizes
    assert [batch.batch_index for batch in batches] == list(range(len(sizes)))
    assert [batch.batch_count for batch in batches] == [len(sizes)] * len(sizes)
    assert [chunk for batch in batches for chunk in batch.page_chunks] == chunks
    assert actual_outputs == outputs
    assert all(arg is ctx for arg, _ in ports.model.calls)
    projected = [
        item["chunk_id"]
        for _, model_request in ports.model.calls
        for item in json.loads(model_request.messages[1].content)["page_chunks"]
    ]
    assert projected == [chunk.chunk_id for chunk in chunks]
    ports.publication.publish_material_result.assert_awaited_once()


@pytest.mark.parametrize(
    ("problem", "stage", "code"),
    [
        ("blank_pdf", "parse_pages", "PDF_PARSE_FAILED"),
        ("revision", "parse_pages", "INPUT_CHANGED"),
        ("embedding_missing_page", "chunk_embed", "EMBEDDING_FAILED"),
        ("empty_generation", "extract_knowledge", "INSUFFICIENT_EVIDENCE"),
        ("model_timeout", "extract_knowledge", "MODEL_TIMEOUT"),
        ("normalize_fails", "validate_sources", "INVALID_SOURCE"),
    ],
)
def test_material_failures_stop_before_publication(problem, stage, code):
    ctx, request, ports, chunks = material_setup(1)
    ports.model = SequenceModel([model_response(knowledge_output(chunks[0].chunk_id))])
    if problem == "blank_pdf":
        parsed = ports.data.parse_material.return_value
        ports.data.parse_material.return_value = parsed.model_copy(
            update={"pages": [page.model_copy(update={"text": " "}) for page in parsed.pages]}
        )
    elif problem == "revision":
        parsed = ports.data.parse_material.return_value
        ports.data.parse_material.return_value = parsed.model_copy(update={"material_revision": 2})
    elif problem == "embedding_missing_page":
        embedded = ports.data.embed_pages.return_value
        ports.data.embed_pages.return_value = embedded.model_copy(update={"unparsed_pages": []})
    elif problem == "empty_generation":
        ports.model = SequenceModel([model_response(knowledge_output())])
    elif problem == "model_timeout":
        ports.model = SequenceModel([ContractError(code, "private source text", True)])
    elif problem == "normalize_fails":
        ports.data.normalize_knowledge.side_effect = ContractError(code, "private source text")

    result = asyncio.run(run_workflow(ctx, request, ports))

    assert isinstance(result, WorkflowFailed)
    assert (result.error.stage, result.error.code) == (stage, code)
    assert result.error.retryable == (problem == "model_timeout")
    assert "private" not in result.error.message
    ports.publication.publish_material_result.assert_not_awaited()


def test_material_retry_restores_parsing_and_embedding_without_repeating_them():
    ctx, request, ports, chunks = material_setup(1)
    store = FakeCheckpointStore()
    ports.checkpoints = store
    ports.model = SequenceModel([ContractError("MODEL_TIMEOUT", "超时。", True)])
    assert isinstance(asyncio.run(run_workflow(ctx, request, ports)), WorkflowFailed)
    assert {checkpoint.stage for checkpoint in store.checkpoints.values()} == {
        "parse_pages",
        "chunk_embed",
    }
    ports.publication.publish_material_result.assert_not_awaited()

    ports.model = SequenceModel([model_response(knowledge_output(chunks[0].chunk_id))])
    result = asyncio.run(run_workflow(ctx, request, ports))

    assert isinstance(result, WorkflowSucceeded)
    ports.data.parse_material.assert_awaited_once()
    ports.data.embed_pages.assert_awaited_once()
    ports.publication.publish_material_result.assert_awaited_once()


def test_metadata_only_checkpoint_can_restore_existing_material_pages():
    ctx, request, ports, chunks = material_setup(1)
    store = FakeCheckpointStore()
    ports.checkpoints = store
    ports.model = SequenceModel([ContractError("MODEL_TIMEOUT", "超时。", True)])
    assert isinstance(asyncio.run(run_workflow(ctx, request, ports)), WorkflowFailed)

    legacy = checkpoint_port()
    legacy.load_checkpoint.side_effect = store.load_checkpoint
    ports.checkpoints = legacy
    ports.data.load_material_pages.return_value = ports.data.parse_material.return_value
    ports.model = SequenceModel([model_response(knowledge_output(chunks[0].chunk_id))])
    result = asyncio.run(run_workflow(ctx, request, ports))

    assert isinstance(result, WorkflowSucceeded)
    ports.data.parse_material.assert_awaited_once()
    ports.data.load_material_pages.assert_awaited_once_with(ctx, request.material_id)
    assert ports.data.embed_pages.await_count == 2
    legacy.save_checkpoint.assert_not_awaited()


def test_dense_ocr_chunks_are_split_without_losing_evidence():
    sizes = [477, 573, 584, 368, 560, 455, 576, 555, 157]
    _, _, ports, chunks = material_setup(len(sizes))
    dense = [
        chunk.model_copy(update={"text": "图" * size})
        for chunk, size in zip(chunks, sizes, strict=True)
    ]
    embedded = ports.data.embed_pages.return_value.model_copy(update={"chunks": dense})
    batches = _batches("course", embedded)
    assert [len(b.page_chunks) for b in batches] == [3, 3, 3]
    assert [c for b in batches for c in b.page_chunks] == dense
    assert [(b.batch_index, b.batch_count) for b in batches] == [(0, 3), (1, 3), (2, 3)]
