from typing import Annotated

from fastapi import APIRouter, Depends, Response, status

from app.application.schemas.api.generated import (
    CurrentUserResponse,
    ErrorResponse,
    RegisterRequest,
    User,
)
from app.application.services.accounts_courses.account_session import AccountSessionService
from app.application.services.accounts_courses.registration import RegistrationService
from app.entrypoints.api.dependencies import (
    AccountSessionRequest,
    get_account_session_request,
    get_account_session_service,
    get_registration_service,
    require_same_origin_json,
)

router = APIRouter(prefix="/api", tags=["P0"])


@router.post(
    "/users",
    operation_id="api01",
    status_code=status.HTTP_201_CREATED,
    response_model=User,
    dependencies=[Depends(require_same_origin_json)],
    responses={code: {"model": ErrorResponse} for code in (400, 403, 409, 422, 500, 503)},
    openapi_extra={
        "parameters": [
            {"name": "Origin", "in": "header", "required": True, "schema": {"type": "string"}}
        ]
    },
)
async def register_user(
    payload: RegisterRequest,
    service: Annotated[RegistrationService, Depends(get_registration_service)],
) -> User:
    return await service.register(payload)


@router.get(
    "/users/me",
    operation_id="api04",
    response_model=CurrentUserResponse,
    responses={code: {"model": ErrorResponse} for code in (401, 403, 500, 503)},
)
async def get_current_user(
    response: Response,
    account_session: Annotated[AccountSessionRequest, Depends(get_account_session_request)],
    service: Annotated[AccountSessionService, Depends(get_account_session_service)],
) -> CurrentUserResponse:
    current_user = await service.get_current_user(account_session.token_hash)
    response.headers["Cache-Control"] = "no-store"
    return current_user
