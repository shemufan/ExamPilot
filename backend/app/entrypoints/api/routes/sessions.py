from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response, status

from app.application.ports.sessions import SESSION_ABSOLUTE_SECONDS
from app.application.schemas.api.generated import ErrorResponse, LoginRequest, LoginResponse
from app.application.services.accounts_courses.account_session import AccountSessionService
from app.application.services.accounts_courses.login import LoginService
from app.entrypoints.api.dependencies import (
    SESSION_COOKIE_NAME,
    SESSION_COOKIE_PATH,
    SESSION_WRITE_HEADERS,
    AccountSessionRequest,
    clear_session_cookie,
    get_account_session_request,
    get_account_session_service,
    get_csrf_header,
    get_login_client_ip,
    get_login_service,
    require_same_origin,
    require_same_origin_json,
    session_cookie_secure,
)

router = APIRouter(prefix="/api", tags=["P0"])


@router.post(
    "/sessions",
    operation_id="api02",
    response_model=LoginResponse,
    dependencies=[Depends(require_same_origin_json)],
    responses={
        200: {"headers": {"Set-Cookie": {"schema": {"type": "string"}}}},
        **{code: {"model": ErrorResponse} for code in (400, 401, 403, 422, 500, 503)},
        429: {"model": ErrorResponse, "headers": {"Retry-After": {"schema": {"type": "integer"}}}},
    },
    openapi_extra={
        "parameters": [
            {"name": "Origin", "in": "header", "required": True, "schema": {"type": "string"}}
        ]
    },
)
async def create_session(
    payload: LoginRequest,
    request: Request,
    response: Response,
    service: Annotated[LoginService, Depends(get_login_service)],
    client_ip: Annotated[str, Depends(get_login_client_ip)],
) -> LoginResponse:
    secure = session_cookie_secure(request)
    result = await service.login(payload, client_ip)
    response.set_cookie(
        SESSION_COOKIE_NAME,
        result.session_token,
        max_age=SESSION_ABSOLUTE_SECONDS,
        path=SESSION_COOKIE_PATH,
        secure=secure,
        httponly=True,
        samesite="lax",
    )
    response.headers["Cache-Control"] = "no-store"
    return result.response


@router.delete(
    "/sessions/current",
    operation_id="api03",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    dependencies=[Depends(require_same_origin)],
    responses={
        204: {"headers": {"Set-Cookie": {"schema": {"type": "string"}}}},
        **{code: {"model": ErrorResponse} for code in (401, 403, 500, 503)},
    },
    openapi_extra=SESSION_WRITE_HEADERS,
)
async def delete_current_session(
    response: Response,
    account_session: Annotated[AccountSessionRequest, Depends(get_account_session_request)],
    csrf_token: Annotated[str | None, Depends(get_csrf_header)],
    service: Annotated[AccountSessionService, Depends(get_account_session_service)],
) -> None:
    await service.logout(account_session.token_hash, csrf_token)
    clear_session_cookie(response, account_session.secure_cookie)
