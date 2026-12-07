import asyncio

import pytest
from backend.tests.fakes.workflow_ports import FakeWorkflowPorts, job_context

from app.application.ports import ContractError
from app.application.schemas.internal import (
    AssessmentWorkflowRequest,
    InitialPlanWorkflowRequest,
    MaterialWorkflowRequest,
    QuestionWorkflowRequest,
    WorkflowCancelled,
    WorkflowFailed,
)
from app.application.workflows.dispatcher import run_workflow


@pytest.mark.parametrize(
    ("ctx", "workflow_request", "stage"),
    [
        (
            job_context("material_processing"),
            MaterialWorkflowRequest(
                kind="material_processing", material_id="other", material_revision=1
            ),
            "validate",
        ),
        (
            job_context("material_processing", allowed_course_ids=["course_01", "course_02"]),
            MaterialWorkflowRequest(
                kind="material_processing", material_id="material_01", material_revision=1
            ),
            "validate",
        ),
        (
            job_context("plan_generation"),
            AssessmentWorkflowRequest(
                kind="assessment_generation",
                course_id="course_01",
                knowledge_point_ids=[],
                question_count=1,
                assessment_kind="diagnostic",
            ),
            "load_scope",
        ),
        (
            job_context("plan_generation"),
            InitialPlanWorkflowRequest(
                kind="plan_generation",
                course_ids=["other"],
                base_plan_version_id=None,
                mode="initial",
            ),
            "load_snapshot",
        ),
        (
            job_context("course_question"),
            QuestionWorkflowRequest(kind="course_question", course_id="course_01", question="题目"),
            "load_scope",
        ),
    ],
)
def test_dispatcher_refuses_invalid_scope_or_unsupported_job_before_ports(
    ctx, workflow_request, stage
):
    ports = FakeWorkflowPorts()
    result = asyncio.run(run_workflow(ctx, workflow_request, ports))

    assert isinstance(result, WorkflowFailed)
    assert result.error.stage == stage
    assert result.error.code == "INTERNAL_ERROR"
    assert not result.error.retryable
    assert result.result is None
    ports.checkpoints.check_job.assert_not_awaited()
    assert not ports.data.mock_calls
    assert not ports.publication.mock_calls
    assert not ports.model.calls


def test_cancelled_job_at_entry_returns_typed_cancellation():
    ctx = job_context("material_processing")
    request = MaterialWorkflowRequest(
        kind="material_processing", material_id="material_01", material_revision=1
    )
    ports = FakeWorkflowPorts()
    ports.checkpoints.check_job.side_effect = ContractError(
        "JOB_CANCELLED", "private PDF content", details={"private": "raw text"}
    )
    result = asyncio.run(run_workflow(ctx, request, ports))

    assert isinstance(result, WorkflowCancelled)
    assert result.error.code == "JOB_CANCELLED"
    assert result.error.stage == "validate"
    assert not result.error.details
    assert "private" not in result.error.message
    assert not ports.data.mock_calls


def test_coroutine_cancellation_escapes_dispatcher():
    ctx = job_context("material_processing")
    request = MaterialWorkflowRequest(
        kind="material_processing", material_id="material_01", material_revision=1
    )
    ports = FakeWorkflowPorts()
    ports.checkpoints.check_job.side_effect = asyncio.CancelledError()

    with pytest.raises(asyncio.CancelledError):
        asyncio.run(run_workflow(ctx, request, ports))

    assert not ports.publication.mock_calls


def test_malformed_request_discriminator_does_not_raise_outside_dispatcher():
    ctx = job_context("material_processing")
    request = MaterialWorkflowRequest(
        kind="material_processing", material_id="material_01", material_revision=1
    ).model_copy(update={"kind": ["unexpected"]})
    ports = FakeWorkflowPorts()

    result = asyncio.run(run_workflow(ctx, request, ports))

    assert isinstance(result, WorkflowFailed)
    assert result.error.stage == "validate"
    ports.checkpoints.check_job.assert_not_awaited()
