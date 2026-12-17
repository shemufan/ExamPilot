from dataclasses import dataclass, field
from typing import Protocol

from app.application.schemas.api.generated import (
    Assessment,
    AssessmentCreateRequest,
    AssessmentList,
    AssessmentResult,
    AssessmentSummary,
    DeletePreview,
    DeleteResponse,
    JobReceipt,
    MasteryList,
    MasteryMutationResponse,
    QuestionFeedbackRequest,
    QuestionFeedbackResponse,
    SelfAssessmentRequest,
)
from app.domain.contract_types import AssessmentKind, AssessmentStatus, OptionId


@dataclass(frozen=True)
class AssessmentQuery:
    kind: AssessmentKind | None
    status: AssessmentStatus | None
    limit: int
    offset: int


@dataclass(frozen=True)
class AssessmentWrite:
    token_hash: bytes = field(repr=False)
    csrf: str | None = field(repr=False)


class AssessmentRepository(Protocol):
    async def create(
        self, auth: AssessmentWrite, course_id: str, payload: AssessmentCreateRequest
    ) -> JobReceipt: ...
    async def list(
        self, token_hash: bytes, course_id: str, query: AssessmentQuery
    ) -> AssessmentList: ...
    async def get(self, token_hash: bytes, assessment_id: str) -> Assessment: ...
    async def submit(
        self, auth: AssessmentWrite, assessment_id: str, answers: dict[str, OptionId], key: str
    ) -> AssessmentResult: ...
    async def results(self, token_hash: bytes, assessment_id: str) -> AssessmentResult: ...
    async def feedback(
        self,
        auth: AssessmentWrite,
        assessment_id: str,
        question_id: str,
        payload: QuestionFeedbackRequest,
    ) -> QuestionFeedbackResponse: ...
    async def mastery(self, token_hash: bytes, course_id: str) -> MasteryList: ...
    async def self_assessment(
        self, auth: AssessmentWrite, point_id: str, payload: SelfAssessmentRequest
    ) -> MasteryMutationResponse: ...
    async def preview_delete(
        self, token_hash: bytes, assessment_id: str, submission_id: str
    ) -> DeletePreview: ...
    async def delete(
        self, auth: AssessmentWrite, assessment_id: str, submission_id: str, token: str, key: str
    ) -> DeleteResponse: ...

    async def retake(
        self, auth: AssessmentWrite, assessment_id: str, key: str
    ) -> AssessmentSummary: ...
