from hashlib import sha256

from app.application.errors import ContractError
from app.application.ports.courses import CourseDeleteRepository
from app.application.schemas.api.generated import DeleteResponse


class CourseDeleteService:
    def __init__(self, courses: CourseDeleteRepository) -> None:
        self.courses = courses

    async def delete(
        self,
        token_hash: bytes,
        csrf_token: str | None,
        course_id: str,
        delete_token: str,
        idempotency_key: str,
    ) -> DeleteResponse:
        if "\x00" in idempotency_key:
            raise ContractError(
                "INVALID_INPUT", "幂等键包含不支持的字符。", details={"field": "Idempotency-Key"}
            )
        return await self.courses.delete_course(
            token_hash,
            csrf_token,
            course_id,
            delete_token,
            idempotency_key,
            sha256(delete_token.encode("utf-8")).digest(),
        )
