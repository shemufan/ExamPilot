import asyncio
from unittest.mock import AsyncMock

import pytest

from app.application.errors import ContractError
from app.application.ports.assessments import AssessmentWrite
from app.application.schemas.agent.common import EvidenceChunk, KnowledgeRef
from app.application.schemas.api.generated import SubmissionRequest
from app.application.services.assessments_mastery.assessments import AssessmentService
from app.domain.assessments import allocate_questions, percentage
from app.infrastructure.db.repositories.assessment_processing import (
    AssessmentScope,
    build_assessment_batches,
)


def test_scoring_and_empty_results():
    assert percentage(2, 3) == 66.67
    assert percentage(0, 1) == 0
    assert percentage(0, 0) is None


def test_duplicate_question_ids_are_rejected_before_calling_the_repository():
    repository = AsyncMock()
    service = AssessmentService(repository)
    body = SubmissionRequest.model_validate(
        {
            "answers": [
                {"questionId": "q_01", "optionId": "A"},
                {"questionId": "q_01", "optionId": "B"},
            ],
            "idempotencyKey": "key",
        }
    )
    with pytest.raises(ContractError) as error:
        asyncio.run(service.submit(AssessmentWrite(b"hash", "csrf"), "assessment", body))
    assert error.value.code == "INVALID_ANSWERS"
    repository.submit.assert_not_called()


@pytest.mark.parametrize("total,batch_sizes", [(11, [10, 1]), (20, [10, 10])])
def test_batches_use_the_entire_paper_allocation_and_retain_direct_sources(total, batch_sizes):
    points = {
        point: KnowledgeRef(
            course_id="course",
            knowledge_point_id=point,
            title=point,
            chapter="Chapter",
            description="",
            origin="generated",
            included=True,
            source_chunk_ids=[f"chunk_{point}"],
        )
        for point in ("p1", "p2", "p3")
    }
    evidence = {
        f"chunk_{point}": EvidenceChunk(
            chunk_id=f"chunk_{point}", material_id="material", page=1, text=point
        )
        for point in points
    }
    quotas = allocate_questions(list(points), total)
    scope = AssessmentScope(points, evidence, "fixture")
    plan = build_assessment_batches(
        "course",
        "diagnostic",
        quotas,
        scope,
        {point: [f"chunk_{point}"] for point in points},
        {chunk_id: 10 for chunk_id in evidence},
    )
    assert [batch.question_count for batch in plan.batches] == batch_sizes
    assert [(item.knowledge_point_id, item.count) for item in plan.allocations] == list(
        quotas.items()
    )
    for batch in plan.batches:
        available = {chunk.chunk_id for chunk in batch.evidence_chunks}
        assert all(
            available.intersection(point.source_chunk_ids) for point in batch.knowledge_points
        )
