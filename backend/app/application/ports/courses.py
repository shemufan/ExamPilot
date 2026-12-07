from typing import Protocol

from app.application.schemas.api.generated import Course, CourseCreateRequest, CoursePatchRequest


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


class CourseDetailRepository(Protocol):
    async def get_course(self, token_hash: bytes, course_id: str) -> Course | None: ...


class CourseUpdateRepository(Protocol):
    async def update_course(
        self,
        token_hash: bytes,
        csrf_token: str | None,
        course_id: str,
        payload: CoursePatchRequest,
    ) -> tuple[Course, int]: ...
