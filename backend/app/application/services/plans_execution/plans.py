from app.application.errors import ContractError
from app.application.ports.plans import PlanRepository, PlanWrite
from app.application.schemas.api.generated import (
    DraftDecisionRequest,
    DraftRejectionResponse,
    JobReceipt,
    PlanChatHistoryResponse,
    PlanChatMessage,
    PlanChatMessageCreateRequest,
    PlanChatRouteRequest,
    PlanChatRouteResponse,
    PlanConfirmationResponse,
    PlanCreateRequest,
    PlanDraft,
    PlanDraftPatchRequest,
    PlanVersionActivateRequest,
    PlanVersionPatchRequest,
    PlanVersionSummary,
    TaskProgressRequest,
    TaskProgressResponse,
)


def _require_idempotency_key(key: str) -> None:
    if "\x00" in key:
        raise ContractError("INVALID_INPUT", "幂等键包含不支持的字符。")


class PlanService:
    def __init__(self, repository: PlanRepository) -> None:
        self.repository = repository

    async def create(self, auth: PlanWrite, payload: PlanCreateRequest) -> JobReceipt | PlanDraft:
        _require_idempotency_key(payload.idempotency_key)
        payload = payload.model_copy(update={"course_ids": sorted(payload.course_ids)})
        return await self.repository.create(auth, payload)

    async def edit(
        self, auth: PlanWrite, draft_id: str, payload: PlanDraftPatchRequest
    ) -> PlanDraft:
        _require_idempotency_key(payload.idempotency_key)
        if len({edit.task_key for edit in payload.task_edits}) != len(payload.task_edits):
            raise ContractError("INVALID_INPUT", "同一任务只能编辑一次。")
        if any(edit.model_fields_set == {"task_key"} for edit in payload.task_edits):
            raise ContractError("INVALID_INPUT", "每项任务编辑至少需要一个待修改字段。")
        ordered = sorted(payload.task_edits, key=lambda edit: edit.task_key)
        return await self.repository.edit(
            auth, draft_id, payload.model_copy(update={"task_edits": ordered})
        )

    async def confirm(
        self, auth: PlanWrite, draft_id: str, payload: DraftDecisionRequest
    ) -> PlanConfirmationResponse:
        _require_idempotency_key(payload.idempotency_key)
        return await self.repository.confirm(auth, draft_id, payload)

    async def reject(
        self, auth: PlanWrite, draft_id: str, payload: DraftDecisionRequest
    ) -> DraftRejectionResponse:
        _require_idempotency_key(payload.idempotency_key)
        return await self.repository.reject(auth, draft_id, payload)

    async def rename_version(
        self, auth: PlanWrite, version_id: str, payload: PlanVersionPatchRequest
    ) -> PlanVersionSummary:
        return await self.repository.rename_version(auth, version_id, payload)

    async def activate_version(
        self, auth: PlanWrite, version_id: str, payload: PlanVersionActivateRequest
    ) -> PlanConfirmationResponse:
        _require_idempotency_key(payload.idempotency_key)
        return await self.repository.activate_version(auth, version_id, payload)

    async def route_chat(
        self, auth: PlanWrite, payload: PlanChatRouteRequest
    ) -> PlanChatRouteResponse:
        return await self.repository.route_chat(auth, payload)

    async def list_chat_messages(
        self, token_hash: bytes, plan_version_id: str | None
    ) -> PlanChatHistoryResponse:
        return await self.repository.list_chat_messages(token_hash, plan_version_id)

    async def save_chat_message(
        self, auth: PlanWrite, payload: PlanChatMessageCreateRequest
    ) -> PlanChatMessage:
        return await self.repository.save_chat_message(auth, payload)

    async def clear_chat_messages(self, auth: PlanWrite, plan_version_id: str | None) -> None:
        await self.repository.clear_chat_messages(auth, plan_version_id)

    async def update_progress(
        self, auth: PlanWrite, task_key: str, payload: TaskProgressRequest
    ) -> TaskProgressResponse:
        _require_idempotency_key(payload.idempotency_key)
        if (payload.status == "completed") != (payload.remaining_minutes == 0):
            raise ContractError("INVALID_INPUT", "完成时剩余时长必须为零，未完成时必须为正数。")
        return await self.repository.update_progress(auth, task_key, payload)
