from dataclasses import dataclass
from typing import Protocol

from app.application.schemas.api.generated import (
    CurrentPlanResponse,
    DraftDecisionRequest,
    DraftRejectionResponse,
    JobReceipt,
    PlanConfirmationResponse,
    PlanCreateRequest,
    PlanDraft,
    PlanDraftList,
    PlanDraftPatchRequest,
    PlanVersion,
    PlanVersionList,
    ProgressResponse,
    TaskProgressRequest,
    TaskProgressResponse,
)
from app.domain.contract_types import PlanDraftStatus


@dataclass(frozen=True)
class PlanWrite:
    token_hash: bytes
    csrf: str | None


class PlanRepository(Protocol):
    async def create(
        self, auth: PlanWrite, payload: PlanCreateRequest
    ) -> JobReceipt | PlanDraft: ...
    async def get_draft(self, token_hash: bytes, draft_id: str) -> PlanDraft: ...
    async def list_drafts(
        self, token_hash: bytes, status: PlanDraftStatus | None, limit: int, offset: int
    ) -> PlanDraftList: ...
    async def edit(
        self, auth: PlanWrite, draft_id: str, payload: PlanDraftPatchRequest
    ) -> PlanDraft: ...
    async def confirm(
        self, auth: PlanWrite, draft_id: str, payload: DraftDecisionRequest
    ) -> PlanConfirmationResponse: ...
    async def reject(
        self, auth: PlanWrite, draft_id: str, payload: DraftDecisionRequest
    ) -> DraftRejectionResponse: ...
    async def current(self, token_hash: bytes) -> CurrentPlanResponse: ...
    async def list_versions(
        self, token_hash: bytes, limit: int, offset: int
    ) -> PlanVersionList: ...
    async def get_version(self, token_hash: bytes, version_id: str) -> PlanVersion: ...
    async def update_progress(
        self, auth: PlanWrite, task_key: str, payload: TaskProgressRequest
    ) -> TaskProgressResponse: ...
    async def progress(self, token_hash: bytes, course_id: str | None) -> ProgressResponse: ...
