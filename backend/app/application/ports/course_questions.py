from typing import Protocol

from app.application.schemas.api.generated import CourseQuestion, CourseQuestionRequest, JobReceipt


class CourseQuestionRepository(Protocol):
    async def create(
        self, token_hash: bytes, csrf: str | None, course_id: str, payload: CourseQuestionRequest
    ) -> JobReceipt: ...

    async def get(self, token_hash: bytes, question_id: str) -> CourseQuestion: ...
