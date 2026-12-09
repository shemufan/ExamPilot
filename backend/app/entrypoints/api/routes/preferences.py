from typing import Annotated

from fastapi import APIRouter, Depends, Response

from app.application.schemas.api.generated import ErrorResponse, Preferences, PreferencesPutRequest
from app.application.services.accounts_courses.preferences import PreferencesService
from app.entrypoints.api.dependencies import (
    SESSION_WRITE_HEADERS,
    AccountSessionRequest,
    get_account_session_request,
    get_csrf_header,
    get_preferences_service,
    require_same_origin_json,
)

router = APIRouter(prefix="/api", tags=["UI-extension"])
Account = Annotated[AccountSessionRequest, Depends(get_account_session_request)]
Service = Annotated[PreferencesService, Depends(get_preferences_service)]
_READ_ERRORS = {code: {"model": ErrorResponse} for code in (401, 403, 500, 503)}


@router.get(
    "/preferences", operation_id="api59", response_model=Preferences, responses=_READ_ERRORS
)
async def get_preferences(response: Response, account: Account, service: Service) -> Preferences:
    result = await service.get(account.token_hash)
    response.headers["Cache-Control"] = "private, no-store"
    return result


@router.put(
    "/preferences",
    operation_id="api60",
    response_model=Preferences,
    dependencies=[Depends(require_same_origin_json)],
    openapi_extra=SESSION_WRITE_HEADERS,
    responses={**_READ_ERRORS, **{code: {"model": ErrorResponse} for code in (400, 409, 422)}},
)
async def save_preferences(
    payload: PreferencesPutRequest,
    response: Response,
    account: Account,
    csrf_token: Annotated[str | None, Depends(get_csrf_header)],
    service: Service,
) -> Preferences:
    result = await service.replace(account.token_hash, csrf_token, payload)
    response.headers["Cache-Control"] = "private, no-store"
    return result
