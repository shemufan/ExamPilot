from typing import Protocol

from app.application.schemas.api.generated import Course, CourseCreateRequest


class CourseCreationRepository(Protocol):
    async def create_course(
        self,
        token_hash: bytes,
        csrf_token: str | None,
        payload: CourseCreateRequest,
        request_hash: bytes,
    ) -> Course: ...


class CourseListingRepository(Protocol):
    async def list_courses(self, token_hash: bytes) -> list[Course]: ...
