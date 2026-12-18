import re
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Body, Depends, Path, Query, Response
from fastapi.responses import JSONResponse
from pydantic import Field, field_validator

from app.application.ports.plans import PlanWrite
from app.application.schemas.api.generated import (
    CurrentPlanResponse,
    DraftDecisionRequest,
    DraftRejectionResponse,
    ErrorResponse,
    JobReceipt,
    PlanChatHistoryResponse,
    PlanChatMessage,
    PlanChatMessageCreateRequest,
    PlanChatRouteRequest,
    PlanChatRouteResponse,
    PlanConfirmationResponse,
    PlanCreateRequest,
    PlanDraft,
    PlanDraftList,
    PlanDraftPatchRequest,
    PlanVersion,
    PlanVersionActivateRequest,
    PlanVersionList,
    PlanVersionPatchRequest,
    PlanVersionSummary,
    ProgressResponse,
    TaskEdit,
    TaskProgressRequest,
    TaskProgressResponse,
)
from app.application.services.plans_execution.plans import PlanService
from app.domain.contract_types import Identifier, PlanDraftStatus
from app.entrypoints.api.dependencies import (
    SESSION_WRITE_HEADERS,
    AccountSessionRequest,
    get_account_session_request,
    get_csrf_header,
    get_plan_service,
    require_same_origin,
    require_same_origin_json,
)

_MINUTE = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:00(?:Z|[+-](?:[01]\d|2[0-3]):[0-5]\d)")


class TaskEditBody(TaskEdit):
    @field_validator("fixed_start_at", mode="before")
    @classmethod
    def parse_fixed_start(cls, value: object) -> object:
        if isinstance(value, str):
            if not _MINUTE.fullmatch(value):
                raise ValueError("Expected a whole-minute RFC 3339 timestamp with a time zone")
            return datetime.fromisoformat(value)
        return value


class PlanPatchBody(PlanDraftPatchRequest):
    task_edits: Annotated[list[TaskEditBody], Field(min_length=1, max_length=200)] = Field(
        alias="taskEdits"
    )


def _no_store(response: Response) -> None:
    response.headers["Cache-Control"] = "private, no-store"


router = APIRouter(prefix="/api", tags=["P0"], dependencies=[Depends(_no_store)])
_READ = {code: {"model": ErrorResponse} for code in (401, 403, 404, 422, 500, 503)}
_WRITE = {**_READ, 400: {"model": ErrorResponse}, 409: {"model": ErrorResponse}}
_OPTIONS = {
    "dependencies": [Depends(require_same_origin_json)],
    "openapi_extra": SESSION_WRITE_HEADERS,
}

Account = Annotated[AccountSessionRequest, Depends(get_account_session_request)]
Service = Annotated[PlanService, Depends(get_plan_service)]
ResourceId = Annotated[Identifier, Path(alias="id")]
Limit = Annotated[int, Query(ge=1, le=100)]
Offset = Annotated[int, Query(ge=0)]


def _write_auth(
    account: Account, csrf: Annotated[str | None, Depends(get_csrf_header)]
) -> PlanWrite:
    return PlanWrite(account.token_hash, csrf)


Auth = Annotated[PlanWrite, Depends(_write_auth)]


@router.post(
    "/plan-drafts",
    operation_id="api40",
    status_code=202,
    response_model=JobReceipt,
    responses={**_WRITE, 201: {"model": PlanDraft}},
    **_OPTIONS,
)
async def create(
    payload: Annotated[PlanCreateRequest, Body()], auth: Auth, service: Service, response: Response
) -> JobReceipt | JSONResponse:
    result = await service.create(auth, payload)
    if isinstance(result, PlanDraft):
        return JSONResponse(
            result.model_dump(mode="json"), status_code=201, headers=response.headers
        )
    return result


@router.get("/plan-drafts/{id}", operation_id="api41", response_model=PlanDraft, responses=_READ)
async def get_draft(draft_id: ResourceId, account: Account, service: Service) -> PlanDraft:
    return await service.repository.get_draft(account.token_hash, draft_id)


@router.get("/plan-drafts", operation_id="api42", response_model=PlanDraftList, responses=_READ)
async def list_drafts(
    account: Account,
    service: Service,
    status: Annotated[PlanDraftStatus | None, Query()] = None,
    limit: Limit = 50,
    offset: Offset = 0,
) -> PlanDraftList:
    return await service.repository.list_drafts(account.token_hash, status, limit, offset)


@router.patch(
    "/plan-drafts/{id}",
    operation_id="api43",
    response_model=PlanDraft,
    responses=_WRITE,
    **_OPTIONS,
)
async def edit(
    draft_id: ResourceId, payload: PlanPatchBody, auth: Auth, service: Service
) -> PlanDraft:
    return await service.edit(auth, draft_id, payload)


@router.post(
    "/plan-drafts/{id}/confirm",
    operation_id="api44",
    response_model=PlanConfirmationResponse,
    responses=_WRITE,
    **_OPTIONS,
)
async def confirm(
    draft_id: ResourceId, payload: DraftDecisionRequest, auth: Auth, service: Service
) -> PlanConfirmationResponse:
    return await service.confirm(auth, draft_id, payload)


@router.post(
    "/plan-drafts/{id}/reject",
    operation_id="api45",
    response_model=DraftRejectionResponse,
    responses=_WRITE,
    **_OPTIONS,
)
async def reject(
    draft_id: ResourceId, payload: DraftDecisionRequest, auth: Auth, service: Service
) -> DraftRejectionResponse:
    return await service.reject(auth, draft_id, payload)


@router.get(
    "/plans/current", operation_id="api46", response_model=CurrentPlanResponse, responses=_READ
)
async def current(account: Account, service: Service) -> CurrentPlanResponse:
    return await service.repository.current(account.token_hash)


@router.get(
    "/plans/versions", operation_id="api47", response_model=PlanVersionList, responses=_READ
)
async def list_versions(
    account: Account, service: Service, limit: Limit = 50, offset: Offset = 0
) -> PlanVersionList:
    return await service.repository.list_versions(account.token_hash, limit, offset)


@router.get(
    "/plans/versions/{id}", operation_id="api48", response_model=PlanVersion, responses=_READ
)
async def get_version(version_id: ResourceId, account: Account, service: Service) -> PlanVersion:
    return await service.repository.get_version(account.token_hash, version_id)


@router.patch(
    "/plans/versions/{id}",
    operation_id="api67",
    response_model=PlanVersionSummary,
    responses={**_WRITE, 429: {"model": ErrorResponse}},
    **_OPTIONS,
)
async def rename_version(
    version_id: ResourceId,
    payload: PlanVersionPatchRequest,
    auth: Auth,
    service: Service,
) -> PlanVersionSummary:
    return await service.rename_version(auth, version_id, payload)


@router.post(
    "/plans/versions/{id}/activate",
    operation_id="api68",
    response_model=PlanConfirmationResponse,
    responses={**_WRITE, 429: {"model": ErrorResponse}},
    **_OPTIONS,
)
async def activate_version(
    version_id: ResourceId,
    payload: PlanVersionActivateRequest,
    auth: Auth,
    service: Service,
) -> PlanConfirmationResponse:
    return await service.activate_version(auth, version_id, payload)


@router.post(
    "/plans/chat-route",
    operation_id="api69",
    response_model=PlanChatRouteResponse,
    responses={**_WRITE, 429: {"model": ErrorResponse}},
    **_OPTIONS,
)
async def route_chat(
    payload: PlanChatRouteRequest,
    auth: Auth,
    service: Service,
) -> PlanChatRouteResponse:
    return await service.route_chat(auth, payload)


@router.get(
    "/plans/chat-messages",
    operation_id="api70",
    response_model=PlanChatHistoryResponse,
    responses={**_READ, 400: {"model": ErrorResponse}, 429: {"model": ErrorResponse}},
)
async def list_chat_messages(
    account: Account,
    service: Service,
    plan_version_id: Annotated[Identifier | None, Query(alias="planVersionId")] = None,
) -> PlanChatHistoryResponse:
    return await service.list_chat_messages(account.token_hash, plan_version_id)


@router.post(
    "/plans/chat-messages",
    operation_id="api71",
    response_model=PlanChatMessage,
    responses={**_WRITE, 429: {"model": ErrorResponse}},
    **_OPTIONS,
)
async def save_chat_message(
    payload: PlanChatMessageCreateRequest,
    auth: Auth,
    service: Service,
) -> PlanChatMessage:
    return await service.save_chat_message(auth, payload)


@router.delete(
    "/plans/chat-messages",
    operation_id="api72",
    status_code=204,
    response_class=Response,
    dependencies=[Depends(require_same_origin)],
    openapi_extra=SESSION_WRITE_HEADERS,
    responses={**_WRITE, 429: {"model": ErrorResponse}},
)
async def clear_chat_messages(
    auth: Auth,
    service: Service,
    plan_version_id: Annotated[Identifier | None, Query(alias="planVersionId")] = None,
) -> None:
    await service.clear_chat_messages(auth, plan_version_id)


@router.patch(
    "/plans/current/tasks/{taskKey}/progress",
    operation_id="api49",
    response_model=TaskProgressResponse,
    responses=_WRITE,
    **_OPTIONS,
)
async def update_progress(
    task_key: Annotated[Identifier, Path(alias="taskKey")],
    payload: TaskProgressRequest,
    auth: Auth,
    service: Service,
) -> TaskProgressResponse:
    return await service.update_progress(auth, task_key, payload)


@router.get("/progress", operation_id="api50", response_model=ProgressResponse, responses=_READ)
async def progress(
    account: Account,
    service: Service,
    course_id: Annotated[Identifier | None, Query(alias="courseId")] = None,
) -> ProgressResponse:
    return await service.repository.progress(account.token_hash, course_id)
