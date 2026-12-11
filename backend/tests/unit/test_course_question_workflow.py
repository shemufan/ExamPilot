import asyncio
import json

import pytest
from backend.tests.fakes.agent_ports import FakeModelPort
from backend.tests.fakes.workflow_ports import (
    FakeCheckpointStore,
    FakeWorkflowPorts,
    job_context,
    model_response,
)

from app.application.schemas.agent import QuestionInput, QuestionOutput
from app.application.schemas.agent.common import EvidenceChunk
from app.application.schemas.internal import CourseQuestionResult, QuestionWorkflowRequest
from app.application.workflows.dispatcher import run_workflow

EVIDENCE = EvidenceChunk(
    chunk_id="chunk_01", material_id="pdf_01", page=12, text="轮转调度使用时间片。"
)


def setup_question(question, evidence):
    ctx = job_context("course_question")
    request = QuestionWorkflowRequest(
        kind="course_question", course_id="course_01", question=question
    )
    input = QuestionInput(
        schema_version="1.0",
        course_id=request.course_id,
        question=request.question,
        evidence_chunks=evidence,
        material_available=bool(evidence),
    )
    ports = FakeWorkflowPorts(checkpoints=FakeCheckpointStore())
    ports.data.load_question_input.return_value = input
    ports.publication.publish_question_result.return_value = CourseQuestionResult(
        type="course_question", question_id="question_01"
    )
    return ctx, request, input, ports


def test_course_question_can_resume_an_answer_against_unchanged_evidence():
    ctx, request, input, ports = setup_question("时间片轮转是什么？", [EVIDENCE])
    output = QuestionOutput(
        schema_version="1.0",
        answer_parts=[
            {"type": "course_evidence", "text": EVIDENCE.text, "source_chunk_ids": ["chunk_01"]},
            {"type": "general_explanation", "text": "任务依次获得处理器。", "source_chunk_ids": []},
        ],
        limitations=[],
    )
    ports.model = FakeModelPort(model_response(output))

    result = asyncio.run(run_workflow(ctx, request, ports))
    assert result.status == "succeeded", result
    ports.publication.publish_question_result.assert_awaited_once_with(ctx, input, output)
    ((_, sent),) = ports.model.calls
    assert sent.allowed_tools == []
    assert json.loads(sent.messages[-1].content)["evidence_chunks"] == [EVIDENCE.model_dump()]

    resumed = ctx.model_copy(update={"generation": 2})
    ports.checkpoints.active_generation = 2
    assert asyncio.run(run_workflow(resumed, request, ports)).result == result.result
    assert len(ports.model.calls) == 1


@pytest.mark.parametrize("chunks", [[], [EVIDENCE]])
def test_unretrieved_citations_fail_without_checkpoint_or_publication(chunks):
    ctx, request, _, ports = setup_question("时间片轮转是什么？", chunks)
    output = QuestionOutput(
        schema_version="1.0",
        answer_parts=[
            {"type": "course_evidence", "text": "来自其他课程。", "source_chunk_ids": ["other"]}
        ],
        limitations=[],
    )
    ports.model = FakeModelPort(model_response(output))
    result = asyncio.run(run_workflow(ctx, request, ports))

    assert result.status == "failed"
    assert result.error.code == "INVALID_SOURCE"
    assert result.error.stage == "generate_answer"
    assert not ports.checkpoints.checkpoints
    ports.publication.publish_question_result.assert_not_awaited()


@pytest.mark.parametrize("question", ["本门课程的期末考试范围是什么？", "我们老师叫什么？"])
def test_course_specific_question_without_material_returns_limitations_without_model(question):
    ctx, request, _, ports = setup_question(question, [])
    result = asyncio.run(run_workflow(ctx, request, ports))

    assert result.status == "succeeded", result
    output = ports.publication.publish_question_result.await_args.args[-1]
    assert not output.answer_parts
    assert output.limitations
    assert not ports.model.calls


def test_general_question_without_material_can_return_uncited_explanation():
    ctx, request, input, ports = setup_question("时间片轮转是什么？", [])
    output = QuestionOutput(
        schema_version="1.0",
        answer_parts=[
            {"type": "general_explanation", "text": "任务依次获得处理器。", "source_chunk_ids": []}
        ],
        limitations=[],
    )
    ports.model = FakeModelPort(model_response(output))
    result = asyncio.run(run_workflow(ctx, request, ports))

    assert result.status == "succeeded", result
    ports.publication.publish_question_result.assert_awaited_once_with(ctx, input, output)


def test_course_question_preserves_verbatim_highlights_and_filters_unmatched():
    ctx, request, _, ports = setup_question("时间片轮转是什么？", [EVIDENCE])
    mixed_output = QuestionOutput(
        schema_version="1.0",
        answer_parts=[
            {
                "type": "course_evidence",
                "text": EVIDENCE.text,
                "source_chunk_ids": ["chunk_01"],
                "highlights": ["**时间片**", "不存在的高亮片段", ""],
            }
        ],
        limitations=[],
    )
    ports.model = FakeModelPort(model_response(mixed_output))
    ok = asyncio.run(run_workflow(ctx, request, ports))
    assert ok.status == "succeeded", ok
    published = ports.publication.publish_question_result.await_args.args[-1]
    assert published.answer_parts[0].highlights == ["时间片"]

    bad_ctx, bad_request, _, bad_ports = setup_question("时间片轮转是什么？", [EVIDENCE])
    nul_output = QuestionOutput(
        schema_version="1.0",
        answer_parts=[
            {
                "type": "course_evidence",
                "text": EVIDENCE.text,
                "source_chunk_ids": ["chunk_01"],
                "highlights": ["时间\x00片"],
            }
        ],
        limitations=[],
    )
    bad_ports.model = FakeModelPort(model_response(nul_output))
    failed = asyncio.run(run_workflow(bad_ctx, bad_request, bad_ports))
    assert failed.status == "failed"
    assert failed.error.code == "MODEL_OUTPUT_INVALID"
    bad_ports.publication.publish_question_result.assert_not_awaited()
