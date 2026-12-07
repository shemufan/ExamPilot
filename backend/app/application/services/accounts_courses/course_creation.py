import json
from datetime import UTC
from hashlib import sha256

from app.application.errors import ContractError
from app.application.ports.courses import CourseCreationRepository
from app.application.schemas.api.generated import Course, CourseCreateRequest


class CourseCreationService:
    def __init__(self, courses: CourseCreationRepository) -> None:
        self.courses = courses

    async def create(
        self, token_hash: bytes, csrf_token: str | None, payload: CourseCreateRequest
    ) -> Course:
        for field, value in (
            ("name", payload.name),
            ("description", payload.description),
            ("idempotencyKey", payload.idempotency_key),
        ):
            if "\x00" in value:
                raise ContractError(
                    "INVALID_INPUT", "输入包含不支持的字符。", details={"field": field}
                )

        if payload.exam_at is not None:
            try:
                exam_at = payload.exam_at.astimezone(UTC)
            except OverflowError:
                raise ContractError(
                    "INVALID_INPUT", "考试时间超出支持的范围。", details={"field": "examAt"}
                ) from None
            payload = payload.model_copy(update={"exam_at": exam_at})

        request_body = payload.model_dump(mode="json", exclude={"idempotency_key"})
        canonical_body = json.dumps(request_body, sort_keys=True, separators=(",", ":"))
        request_hash = sha256(canonical_body.encode("utf-8")).digest()
        return await self.courses.create_course(token_hash, csrf_token, payload, request_hash)
