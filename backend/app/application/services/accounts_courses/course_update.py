from datetime import UTC, datetime

from app.application.errors import ContractError
from app.application.ports.courses import CourseUpdateRepository
from app.application.schemas.api.generated import (
    CourseMutationResponse,
    CoursePatchRequest,
    DiagnosticDecisionRequest,
    DiagnosticDecisionResponse,
)


class CourseUpdateService:
    def __init__(self, courses: CourseUpdateRepository) -> None:
        self.courses = courses

    async def update_diagnostic_decision(
        self,
        token_hash: bytes,
        csrf_token: str | None,
        course_id: str,
        payload: DiagnosticDecisionRequest,
    ) -> DiagnosticDecisionResponse:
        return await self.courses.update_diagnostic_decision(
            token_hash, csrf_token, course_id, payload
        )

    async def update(
        self, token_hash: bytes, csrf_token: str | None, course_id: str, payload: CoursePatchRequest
    ) -> CourseMutationResponse:
        for field, value in (("name", payload.name), ("description", payload.description)):
            if isinstance(value, str) and "\x00" in value:
                raise ContractError(
                    "INVALID_INPUT", "输入包含不支持的字符。", details={"field": field}
                )

        if isinstance(payload.exam_at, datetime):
            try:
                exam_at = payload.exam_at.astimezone(UTC)
            except OverflowError:
                raise ContractError(
                    "INVALID_INPUT", "考试时间超出支持的范围。", details={"field": "examAt"}
                ) from None
            payload = payload.model_copy(update={"exam_at": exam_at})

        return await self.courses.update_course(token_hash, csrf_token, course_id, payload)
