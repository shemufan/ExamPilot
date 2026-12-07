from dataclasses import dataclass
from typing import Protocol

from app.application.schemas.api.generated import Course, CourseCreateRequest, CoursePatchRequest
from app.domain.delete_previews import DeleteImpact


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


@dataclass(frozen=True)
class CourseDeletePreviewSnapshot:
    user_id: str
    course_id: str
    revision: int
    impact: DeleteImpact


class CourseDeletePreviewRepository(Protocol):
    async def get_delete_preview(
        self, token_hash: bytes, course_id: str
    ) -> CourseDeletePreviewSnapshot | None: ...


class CourseUpdateRepository(Protocol):
    async def update_course(
        self,
        token_hash: bytes,
        csrf_token: str | None,
        course_id: str,
        payload: CoursePatchRequest,
    ) -> tuple[Course, int]: ...
