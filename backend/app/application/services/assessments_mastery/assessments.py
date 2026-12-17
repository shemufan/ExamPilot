from app.application.errors import ContractError
from app.application.ports.assessments import AssessmentQuery, AssessmentRepository, AssessmentWrite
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
    SubmissionRequest,
)


def _validate_key(key: str) -> None:
    if "\x00" in key:
        raise ContractError("INVALID_INPUT", "幂等键包含不支持的字符。")


class AssessmentService:
    def __init__(self, repository: AssessmentRepository) -> None:
        self.repository = repository

    async def create(
        self, auth: AssessmentWrite, course_id: str, payload: AssessmentCreateRequest
    ) -> JobReceipt:
        _validate_key(payload.idempotency_key)
        return await self.repository.create(auth, course_id, payload)

    async def list(
        self, token_hash: bytes, course_id: str, query: AssessmentQuery
    ) -> AssessmentList:
        return await self.repository.list(token_hash, course_id, query)

    async def get(self, token_hash: bytes, assessment_id: str) -> Assessment:
        return await self.repository.get(token_hash, assessment_id)

    async def submit(
        self, auth: AssessmentWrite, assessment_id: str, payload: SubmissionRequest
    ) -> AssessmentResult:
        _validate_key(payload.idempotency_key)
        answers = {item.question_id: item.option_id for item in payload.answers}
        if len(answers) != len(payload.answers):
            raise ContractError("INVALID_ANSWERS", "同一题只能提交一个答案。")
        return await self.repository.submit(auth, assessment_id, answers, payload.idempotency_key)

    async def results(self, token_hash: bytes, assessment_id: str) -> AssessmentResult:
        return await self.repository.results(token_hash, assessment_id)

    async def feedback(
        self,
        auth: AssessmentWrite,
        assessment_id: str,
        question_id: str,
        payload: QuestionFeedbackRequest,
    ) -> QuestionFeedbackResponse:
        _validate_key(payload.idempotency_key)
        if "\x00" in payload.reason:
            raise ContractError("INVALID_INPUT", "反馈原因包含不支持的字符。")
        return await self.repository.feedback(auth, assessment_id, question_id, payload)

    async def mastery(self, token_hash: bytes, course_id: str) -> MasteryList:
        return await self.repository.mastery(token_hash, course_id)

    async def self_assessment(
        self, auth: AssessmentWrite, point_id: str, payload: SelfAssessmentRequest
    ) -> MasteryMutationResponse:
        return await self.repository.self_assessment(auth, point_id, payload)

    async def preview_delete(
        self, token_hash: bytes, assessment_id: str, submission_id: str
    ) -> DeletePreview:
        return await self.repository.preview_delete(token_hash, assessment_id, submission_id)

    async def delete(
        self, auth: AssessmentWrite, assessment_id: str, submission_id: str, token: str, key: str
    ) -> DeleteResponse:
        _validate_key(key)
        return await self.repository.delete(auth, assessment_id, submission_id, token, key)

    async def retake(
        self, auth: AssessmentWrite, assessment_id: str, key: str
    ) -> AssessmentSummary:
        _validate_key(key)
        return await self.repository.retake(auth, assessment_id, key)
