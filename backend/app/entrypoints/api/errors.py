from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from app.application.errors import ContractError

_CONTRACT_ERROR_STATUS = {
    "BAD_REQUEST": 400,
    "INVALID_PDF": 400,
    "INVALID_CREDENTIALS": 401,
    "UNAUTHENTICATED": 401,
    "FORBIDDEN": 403,
    "CSRF_INVALID": 403,
    "MODEL_CONSENT_REQUIRED": 403,
    "MODEL_CONSENT_REVOKED": 403,
    "NOT_FOUND": 404,
    "DELETE_PREVIEW_STALE": 409,
    "IDEMPOTENCY_CONFLICT": 409,
    "INVALID_STATE": 409,
    "JOB_ALREADY_FINISHED": 409,
    "USERNAME_TAKEN": 409,
    "VERSION_CONFLICT": 409,
    "STALE_DRAFT": 409,
    "SCHEDULE_CONFLICT": 409,
    "FILE_TOO_LARGE": 413,
    "UNSUPPORTED_MEDIA_TYPE": 415,
    "INVALID_INPUT": 422,
    "DEPENDENCY_CYCLE": 422,
    "INVALID_SOURCE": 422,
    "INSUFFICIENT_EVIDENCE": 422,
    "INVALID_ANSWERS": 422,
    "LIMIT_EXCEEDED": 422,
    "RATE_LIMITED": 429,
    "SERVICE_UNAVAILABLE": 503,
}


def error_response(
    request: Request,
    status_code: int,
    code: str,
    message: str,
    retryable: bool = False,
    details: dict[str, object] | None = None,
) -> JSONResponse:
    request_id = request.state.request_id
    return JSONResponse(
        status_code=status_code,
        content={
            "error": {
                "code": code,
                "message": message,
                "details": details if details is not None else {},
                "retryable": retryable,
                "requestId": request_id,
            }
        },
        headers={"X-Request-Id": request_id},
    )


def install_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(ContractError)
    async def contract_error(request: Request, error: ContractError) -> JSONResponse:
        response = error_response(
            request,
            _CONTRACT_ERROR_STATUS.get(error.code, 500),
            error.code,
            error.message,
            error.retryable,
            error.details,
        )
        retry_after = error.details.get("retryAfterSeconds")
        if error.code == "RATE_LIMITED" and isinstance(retry_after, int):
            response.headers["Retry-After"] = str(retry_after)
        return response

    @app.exception_handler(RequestValidationError)
    async def invalid_input(request: Request, error: RequestValidationError) -> JSONResponse:
        return error_response(request, 422, "INVALID_INPUT", "请求参数不符合契约。")

    @app.exception_handler(HTTPException)
    async def http_error(request: Request, error: HTTPException) -> JSONResponse:
        code = "NOT_FOUND" if error.status_code == 404 else "BAD_REQUEST"
        return error_response(request, error.status_code, code, "请求的资源或方法不可用。")
