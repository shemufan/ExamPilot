from typing import Annotated

from fastapi import APIRouter, Depends, Header, Path, Query, Request, Response

from app.application.errors import ContractError
from app.application.ports.material_notes import MaterialNoteQuery
from app.application.schemas.api.generated import (
    ErrorResponse,
    Note,
    NoteCreateRequest,
    NoteList,
    NotePatchRequest,
)
from app.application.services.materials_knowledge.material_notes import MaterialNoteService
from app.domain.contract_types import Identifier
from app.entrypoints.api.dependencies import (
    SESSION_WRITE_HEADERS,
    AccountSessionRequest,
    get_account_session_request,
    get_csrf_header,
    get_material_note_service,
    require_same_origin,
    require_same_origin_json,
)


def no_store(response: Response) -> None:
    response.headers["Cache-Control"] = "private, no-store"


router = APIRouter(prefix="/api", tags=["UI-extension"], dependencies=[Depends(no_store)])
_READ_ERRORS = {code: {"model": ErrorResponse} for code in (401, 403, 404, 422, 500, 503)}
_WRITE_ERRORS = {**_READ_ERRORS, 400: {"model": ErrorResponse}, 409: {"model": ErrorResponse}}
_JSON_WRITE = {
    "dependencies": [Depends(require_same_origin_json)],
    "openapi_extra": SESSION_WRITE_HEADERS,
    "responses": _WRITE_ERRORS,
}

Account = Annotated[AccountSessionRequest, Depends(get_account_session_request)]
Service = Annotated[MaterialNoteService, Depends(get_material_note_service)]
ResourceId = Annotated[Identifier, Path(alias="id")]
Csrf = Annotated[str | None, Depends(get_csrf_header)]


def get_note_revision(
    request: Request, if_match: Annotated[str, Header(alias="If-Match", pattern=r'^"[1-9][0-9]*"$')]
) -> int:
    if request.headers.getlist("if-match") != [if_match]:
        raise ContractError("BAD_REQUEST", "If-Match 请求头只能提供一次。")
    try:
        return int(if_match[1:-1])
    except ValueError:
        raise ContractError("INVALID_INPUT", "If-Match 版本号超出支持范围。") from None


@router.get(
    "/materials/{id}/notes",
    operation_id="api61",
    response_model=NoteList,
    responses=_READ_ERRORS,
)
async def list_material_notes(
    material_id: ResourceId,
    account: Account,
    service: Service,
    page: Annotated[int | None, Query(ge=1, le=50)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> NoteList:
    query = MaterialNoteQuery(page=page, limit=limit, offset=offset)
    return await service.list(account.token_hash, material_id, query)


@router.post(
    "/materials/{id}/notes",
    operation_id="api62",
    status_code=201,
    response_model=Note,
    **_JSON_WRITE,
)
async def create_material_note(
    material_id: ResourceId,
    payload: NoteCreateRequest,
    account: Account,
    csrf: Csrf,
    service: Service,
) -> Note:
    return await service.create(account.token_hash, csrf, material_id, payload)


@router.patch("/notes/{id}", operation_id="api63", response_model=Note, **_JSON_WRITE)
async def update_material_note(
    note_id: ResourceId, payload: NotePatchRequest, account: Account, csrf: Csrf, service: Service
) -> Note:
    return await service.update(account.token_hash, csrf, note_id, payload)


@router.delete(
    "/notes/{id}",
    operation_id="api64",
    status_code=204,
    response_class=Response,
    dependencies=[Depends(require_same_origin)],
    openapi_extra=SESSION_WRITE_HEADERS,
    responses=_WRITE_ERRORS,
)
async def delete_material_note(
    note_id: ResourceId,
    revision: Annotated[int, Depends(get_note_revision)],
    account: Account,
    csrf: Csrf,
    service: Service,
) -> None:
    await service.delete(account.token_hash, csrf, note_id, revision)
