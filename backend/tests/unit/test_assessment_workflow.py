import asyncio
import json
from collections import Counter
from unittest.mock import AsyncMock

import pytest
from backend.tests.fakes.workflow_ports import (
    FakeCheckpointStore,
    FakeWorkflowPorts,
    SequenceModel,
    job_context,
    model_response,
)

from app.application.ports import ContractError
from app.application.schemas.agent import AssessmentInput, AssessmentOutput
from app.application.schemas.agent.assessment import QuestionAllocation, ValidatedQuestion
from app.application.schemas.internal import (
    AssessmentResult,
    AssessmentWorkflowRequest,
    ValidatedAssessment,
    WorkflowFailed,
    WorkflowSucceeded,
)
from app.application.workflows.dispatcher import run_workflow


def batch_input(mode, counts):
    count = sum(counts.values())
    return AssessmentInput.model_validate(
        {
            "schema_version": "1.0",
            "course_id": "course_01",
            "kind": mode,
            "question_count": count,
            "knowledge_points": [
                {
                    "knowledge_point_id": point,
                    "course_id": "course_01",
                    "title": f"概念 {point}",
                    "chapter": "第三章",
                    "description": "课程概念。",
                    "source_chunk_ids": [f"chunk_{point}"],
                    "origin": "generated",
                    "included": True,
                }
                for point in counts
            ],
            "evidence_chunks": [
                {
                    "chunk_id": f"chunk_{point}",
                    "material_id": "material_01",
                    "page": 1,
                    "text": f"{point} 为课程概念。",
                }
                for point in counts
            ],
            "question_allocations": [
                {"knowledge_point_id": point, "count": amount} for point, amount in counts.items()
            ],
        }
    )


def batch_output(batch, number):
    questions = [
        {
            "local_key": f"q{index}",
            "knowledge_point_id": allocation.knowledge_point_id,
            "stem": f"Batch {number} concept {allocation.knowledge_point_id} question {index}?",
            "options": [{"option_id": letter, "text": f"选项 {letter}"} for letter in "ABCD"],
            "correct_option_id": "B",
            "explanation": "仅供测试的答案解析。",
            "source_chunk_ids": [f"chunk_{allocation.knowledge_point_id}"],
        }
        for allocation in batch.question_allocations
        for index in range(allocation.count)
    ]
    # Candidate identities are batch-local, not unique across the whole paper.
    for index, question in enumerate(questions):
        question["local_key"] = f"q{index}"
    return AssessmentOutput(schema_version="1.0", questions=questions)


class BatchData:
    def __init__(self, base, plan):
        self.base = base
        self.load_assessment_batches = AsyncMock(return_value=plan)

    def __getattr__(self, name):
        return getattr(self.base, name)


def assessment_setup(mode="diagnostic", *, multi=False, with_loader=True):
    ctx = job_context("assessment_generation")
    ports = FakeWorkflowPorts()
    full_counts = {"A": 6, "B": 5} if multi else {"A": 1}
    batch_counts = [{"A": 6, "B": 4}, {"B": 1}] if multi else [full_counts]
    batches = [batch_input(mode, counts) for counts in batch_counts]
    outputs = [batch_output(batch, number) for number, batch in enumerate(batches)]
    request = AssessmentWorkflowRequest(
        kind="assessment_generation",
        course_id="course_01",
        knowledge_point_ids=list(full_counts),
        question_count=sum(full_counts.values()),
        assessment_kind=mode,
    )
    ports.data.load_assessment_input.return_value = batches[0]
    combined = [question for output in outputs for question in output.questions]
    ports.data.validate_assessment.return_value = ValidatedAssessment(
        course_id=request.course_id,
        kind=mode,
        question_count=request.question_count,
        questions=[
            ValidatedQuestion.model_validate(
                question.model_dump(exclude={"local_key"}) | {"question_id": f"saved_{index}"}
            )
            for index, question in enumerate(combined)
        ],
    )
    ports.publication.publish_assessment.return_value = AssessmentResult(
        type="assessment", assessment_id="assessment_01"
    )
    if multi and with_loader:
        from app.application.workflows.capabilities import AssessmentBatchPlan

        allocations = tuple(
            QuestionAllocation(knowledge_point_id=key, count=value)
            for key, value in full_counts.items()
        )
        ports.data = BatchData(ports.data, AssessmentBatchPlan(allocations, tuple(batches)))
    ports.model = SequenceModel([model_response(output) for output in outputs])
    return ctx, request, ports, batches, outputs


@pytest.mark.parametrize("mode", ["diagnostic", "retest"])
def test_single_assessment_batch_uses_base_data_port_and_returns_only_id(mode):
    ctx, request, ports, batches, outputs = assessment_setup(mode)
    result = asyncio.run(run_workflow(ctx, request, ports))

    assert isinstance(result, WorkflowSucceeded)
    assert result.result == AssessmentResult(type="assessment", assessment_id="assessment_01")
    assert "correct_option_id" not in result.model_dump_json()
    ports.data.load_assessment_input.assert_awaited_once_with(ctx, "course_01", ["A"], 1, mode)
    ports.data.validate_assessment.assert_awaited_once_with(ctx, batches, outputs)
    ports.publication.publish_assessment.assert_awaited_once()


def test_eleven_questions_keep_authoritative_allocations_and_unique_stems():
    ctx, request, ports, batches, outputs = assessment_setup(multi=True)

    result = asyncio.run(run_workflow(ctx, request, ports))

    assert isinstance(result, WorkflowSucceeded)
    ports.data.load_assessment_batches.assert_awaited_once_with(
        ctx, "course_01", ["A", "B"], 11, "diagnostic"
    )
    ports.data.load_assessment_input.assert_not_awaited()
    ports.data.validate_assessment.assert_awaited_once_with(ctx, batches, outputs)
    ports.publication.publish_assessment.assert_awaited_once()
    assert len(ports.model.calls) == 2
    sent = [json.loads(model_request.messages[1].content) for _, model_request in ports.model.calls]
    assert [
        {item["knowledge_point_id"]: item["count"] for item in payload["question_allocations"]}
        for payload in sent
    ] == [{"A": 6, "B": 4}, {"B": 1}]
    published = ports.publication.publish_assessment.await_args.args[1].questions
    assert len({" ".join(question.stem.split()).casefold() for question in published}) == 11
    assert Counter(question.knowledge_point_id for question in published) == {"A": 6, "B": 5}


def test_missing_eleven_question_loader_does_not_cut_down_paper():
    ctx, request, ports, _, _ = assessment_setup(multi=True, with_loader=False)
    result = asyncio.run(run_workflow(ctx, request, ports))
    assert isinstance(result, WorkflowFailed)
    assert (result.error.stage, result.error.code) == ("load_scope", "INTERNAL_ERROR")
    assert not ports.model.calls
    ports.data.load_assessment_input.assert_not_awaited()
    ports.publication.publish_assessment.assert_not_awaited()


@pytest.mark.parametrize(
    "problem", ["allocations", "direct_source", "duplicate", "model", "normalized_count"]
)
def test_assessment_failure_does_not_publish_a_partial_paper(problem):
    ctx, request, ports, batches, outputs = assessment_setup(multi=True)
    plan = ports.data.load_assessment_batches.return_value
    if problem == "allocations":
        a, b = plan.allocations
        ports.data.load_assessment_batches.return_value = type(plan)(
            (a.model_copy(update={"count": 5}), b.model_copy(update={"count": 6})), plan.batches
        )
    elif problem == "direct_source":
        batch = batches[1]
        changed = batch.evidence_chunks[0].model_copy(update={"chunk_id": "other"})
        invalid = batch.model_copy(update={"evidence_chunks": [changed]})
        ports.data.load_assessment_batches.return_value = type(plan)(
            plan.allocations, (batches[0], invalid)
        )
    elif problem == "duplicate":
        duplicate = (
            outputs[1]
            .questions[0]
            .model_copy(update={"stem": outputs[0].questions[0].stem.upper()})
        )
        ports.model = SequenceModel(
            [
                model_response(outputs[0]),
                model_response(AssessmentOutput(schema_version="1.0", questions=[duplicate])),
            ]
        )
    elif problem == "model":
        ports.model = SequenceModel(
            [
                model_response(outputs[0]),
                ContractError("MODEL_TIMEOUT", "sensitive model error", True),
            ]
        )
    else:
        original = ports.data.validate_assessment.return_value
        ports.data.validate_assessment.return_value = original.model_copy(
            update={"question_count": 10, "questions": original.questions[:10]}
        )

    result = asyncio.run(run_workflow(ctx, request, ports))

    expected = {
        "allocations": ("retrieve", "INTERNAL_ERROR"),
        "direct_source": ("retrieve", "INSUFFICIENT_EVIDENCE"),
        "duplicate": ("validate_questions", "MODEL_OUTPUT_INVALID"),
        "model": ("generate_questions", "MODEL_TIMEOUT"),
        "normalized_count": ("validate_questions", "INTERNAL_ERROR"),
    }[problem]
    assert isinstance(result, WorkflowFailed)
    assert (result.error.stage, result.error.code) == expected
    if problem in {"allocations", "direct_source"}:
        assert not ports.model.calls
    if problem != "normalized_count":
        ports.data.validate_assessment.assert_not_awaited()
    ports.publication.publish_assessment.assert_not_awaited()


def test_second_batch_retry_reuses_first_only_after_job_check():
    ctx, request, ports, _, outputs = assessment_setup(multi=True)
    store = FakeCheckpointStore()
    ports.checkpoints = store
    ports.model = SequenceModel(
        [
            model_response(outputs[0]),
            ContractError("MODEL_TIMEOUT", "模型超时。", True),
        ]
    )

    failed = asyncio.run(run_workflow(ctx, request, ports))

    assert isinstance(failed, WorkflowFailed)
    assert failed.error.stage == "generate_questions"
    assert len(store.checkpoints) == 1
    ports.publication.publish_assessment.assert_not_awaited()

    store.active_generation = 2
    successor = ctx.model_copy(update={"generation": 2, "attempt": 2, "lease_owner": "worker_02"})
    ports.model = SequenceModel([model_response(outputs[1])])
    result = asyncio.run(run_workflow(successor, request, ports))

    assert isinstance(result, WorkflowSucceeded)
    assert len(ports.model.calls) == 1
    sent_ctx, sent_request = ports.model.calls[0]
    assert sent_ctx is successor
    assert json.loads(sent_request.messages[1].content)["question_count"] == 1
    payload_position = store.events.index("load_payload")
    assert store.events[payload_position - 1] == "check"
    assert len(store.checkpoints) == 2
    ports.publication.publish_assessment.assert_awaited_once()


def test_revocation_between_checkpoint_metadata_and_payload_prevents_reuse():
    ctx, request, ports, _, outputs = assessment_setup(multi=True)
    store = FakeCheckpointStore()
    ports.checkpoints = store
    ports.model = SequenceModel(
        [
            model_response(outputs[0]),
            ContractError("MODEL_TIMEOUT", "模型超时。", True),
        ]
    )
    assert isinstance(asyncio.run(run_workflow(ctx, request, ports)), WorkflowFailed)
    assert len(store.checkpoints) == 1

    def revoke():
        store.revoked = True

    store.on_checkpoint_hit = revoke
    ports.model = SequenceModel([])
    result = asyncio.run(run_workflow(ctx, request, ports))

    assert isinstance(result, WorkflowFailed)
    assert result.error.code == "MODEL_CONSENT_REVOKED"
    assert "load_payload" not in store.events
    assert not ports.model.calls
    ports.publication.publish_assessment.assert_not_awaited()


@pytest.mark.parametrize("invalid_cache", ["changed_evidence", "missing_payload", "bad_output"])
def test_bad_checkpoint_payload_or_hash_reexecutes_the_affected_batch(invalid_cache):
    ctx, request, ports, batches, outputs = assessment_setup(multi=True)
    store = FakeCheckpointStore()
    ports.checkpoints = store
    ports.model = SequenceModel(
        [
            model_response(outputs[0]),
            ContractError("MODEL_TIMEOUT", "模型超时。", True),
        ]
    )
    assert isinstance(asyncio.run(run_workflow(ctx, request, ports)), WorkflowFailed)
    (payload_key,) = store.payloads
    if invalid_cache == "changed_evidence":
        plan = ports.data.load_assessment_batches.return_value
        first = batches[0]
        chunk = first.evidence_chunks[0].model_copy(update={"text": "同一片段的有效内容已更新。"})
        changed = first.model_copy(update={"evidence_chunks": [chunk, *first.evidence_chunks[1:]]})
        ports.data.load_assessment_batches.return_value = type(plan)(
            plan.allocations, (changed, batches[1])
        )
    elif invalid_cache == "missing_payload":
        del store.payloads[payload_key]
    else:
        store.payloads[payload_key] = outputs[1]
    ports.model = SequenceModel([model_response(output) for output in outputs])

    result = asyncio.run(run_workflow(ctx, request, ports))

    assert isinstance(result, WorkflowSucceeded)
    assert len(ports.model.calls) == 2
    ports.publication.publish_assessment.assert_awaited_once()


def test_publication_authority_rejects_a_worker_superseded_after_precheck():
    ctx, request, ports, _, _ = assessment_setup()
    store = FakeCheckpointStore()
    ports.checkpoints = store
    published = []

    async def reject_stale_executor(sent_ctx, validated):
        store.active_generation = 2
        store.assert_live(sent_ctx)
        published.append(validated)

    ports.publication.publish_assessment.side_effect = reject_stale_executor
    result = asyncio.run(run_workflow(ctx, request, ports))

    assert isinstance(result, WorkflowFailed)
    assert (result.error.stage, result.error.code) == ("publish", "INPUT_CHANGED")
    assert published == []
    ports.publication.publish_assessment.assert_awaited_once()


@pytest.mark.parametrize("response_lost", [False, True])
def test_publish_is_neither_rechecked_after_success_nor_retried_after_lost_response(response_lost):
    ctx, request, ports, _, _ = assessment_setup()
    store = FakeCheckpointStore()
    ports.checkpoints = store
    receipt = ports.publication.publish_assessment.return_value

    async def publish_response(sent_ctx, validated):
        store.assert_live(sent_ctx)
        store.events.append("publish")
        store.revoked = True
        if response_lost:
            raise ConnectionError("private backend response")
        return receipt

    ports.publication.publish_assessment.side_effect = publish_response
    result = asyncio.run(run_workflow(ctx, request, ports))

    if response_lost:
        assert isinstance(result, WorkflowFailed)
        assert result.error.stage == "publish"
    else:
        assert isinstance(result, WorkflowSucceeded)
        assert result.result == receipt
    ports.publication.publish_assessment.assert_awaited_once()
    assert store.events[-1] == "publish"


def test_concurrent_workflows_keep_jobs_and_bound_model_contexts_separate():
    class InterleavedSequence(SequenceModel):
        async def generate_structured(self, ctx, request):
            await asyncio.sleep(0)
            return await super().generate_structured(ctx, request)

    first, request, ports_a, _, outputs_a = assessment_setup()
    original, other_request, ports_b, _, outputs_b = assessment_setup("retest")
    second = original.model_copy(update={"user_id": "other_student", "job_id": "other_job"})
    ports_a.model = InterleavedSequence([model_response(outputs_a[0])])
    ports_b.model = InterleavedSequence([model_response(outputs_b[0])])

    async def run_two():
        return await asyncio.gather(
            run_workflow(first, request, ports_a), run_workflow(second, other_request, ports_b)
        )

    assert all(isinstance(result, WorkflowSucceeded) for result in asyncio.run(run_two()))
    assert ports_a.model.calls[0][0] is first
    assert ports_b.model.calls[0][0] is second
    assert ports_a.publication.publish_assessment.await_args.args[0] is first
    assert ports_b.publication.publish_assessment.await_args.args[0] is second
