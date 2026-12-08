from datetime import UTC, datetime

from app.application.errors import ContractError
from app.application.ports.courses import CourseUpdateRepository
from app.application.schemas.api.generated import (
    CourseMutationResponse,
    CoursePatchRequest,
    DiagnosticDecisionRequest,
    DiagnosticDecisionResponse,
    PlanImpact,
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

        course, input_revision = await self.courses.update_course(
            token_hash, csrf_token, course_id, payload
        )
        # Published plans have no persistence yet, so there are no active tasks to review.
        return CourseMutationResponse(
            course=course,
            input_revision=input_revision,
            plan_impact=PlanImpact(review_suggested=False, affected_task_keys=[], reasons=[]),
        )
