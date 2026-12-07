from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response

from app.application.errors import ContractError
from app.application.ports.sessions import SESSION_ABSOLUTE_SECONDS
from app.application.schemas.api.generated import ErrorResponse, LoginRequest, LoginResponse
from app.application.services.accounts_courses.login import LoginService
from app.entrypoints.api.dependencies import (
    get_login_client_ip,
    get_login_service,
    require_same_origin_json,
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
    local_http_development = (
        request.app.state.runtime.settings.app_env == "development"
        and request.url.scheme == "http"
        and request.url.hostname in {"localhost", "127.0.0.1", "::1"}
    )
    if request.url.scheme != "https" and not local_http_development:
        raise ContractError("FORBIDDEN", "登录必须使用 HTTPS。")

    result = await service.login(payload, client_ip)
    response.set_cookie(
        "ep_session",
        result.session_token,
        max_age=SESSION_ABSOLUTE_SECONDS,
        path="/api",
        secure=not local_http_development,
        httponly=True,
        samesite="lax",
    )
    response.headers["Cache-Control"] = "no-store"
    return result.response
