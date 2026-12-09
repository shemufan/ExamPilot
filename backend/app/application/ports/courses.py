from dataclasses import dataclass
from typing import Protocol

from app.application.schemas.api.generated import (
    Course,
    CourseCreateRequest,
    CourseMutationResponse,
    CoursePatchRequest,
    DeleteCounts,
    DeleteResponse,
    DiagnosticDecisionRequest,
    DiagnosticDecisionResponse,
)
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

    def counts(self) -> DeleteCounts:
        return DeleteCounts(
            materials=len(self.impact.material_ids),
            knowledge_points=len(self.impact.knowledge_point_ids),
            assessments=len(self.impact.assessment_ids),
            submissions=len(self.impact.submission_ids),
            affected_tasks=len(self.impact.affected_task_keys),
        )


class CourseDeletePreviewRepository(Protocol):
    async def get_delete_preview(
        self, token_hash: bytes, course_id: str
    ) -> CourseDeletePreviewSnapshot | None: ...


class CourseDeleteRepository(Protocol):
    async def delete_course(
        self,
        token_hash: bytes,
        csrf_token: str | None,
        course_id: str,
        delete_token: str,
        idempotency_key: str,
        request_hash: bytes,
    ) -> DeleteResponse: ...


class CourseUpdateRepository(Protocol):
    async def update_diagnostic_decision(
        self,
        token_hash: bytes,
        csrf_token: str | None,
        course_id: str,
        payload: DiagnosticDecisionRequest,
    ) -> DiagnosticDecisionResponse: ...

    async def update_course(
        self,
        token_hash: bytes,
        csrf_token: str | None,
        course_id: str,
        payload: CoursePatchRequest,
    ) -> CourseMutationResponse: ...
