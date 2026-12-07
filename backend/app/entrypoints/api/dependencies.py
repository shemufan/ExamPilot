from fastapi import Request

from app.application.errors import ContractError
from app.application.services.accounts_courses.registration import RegistrationService
from app.application.services.health import HealthService


def get_health_service(request: Request) -> HealthService:
    return request.app.state.runtime.health


def get_registration_service(request: Request) -> RegistrationService:
    return request.app.state.runtime.registration


async def require_same_origin_json(request: Request) -> None:
    scheme = request.url.scheme
    default_port = ":443" if scheme == "https" else ":80"
    authority = request.url.netloc.lower().removesuffix(default_port)
    if request.headers.getlist("origin") != [f"{scheme}://{authority}"]:
        raise ContractError("FORBIDDEN", "请求必须来自应用同源。", details={"field": "Origin"})

    media_types = [
        value.partition(";")[0].strip().lower() for value in request.headers.getlist("content-type")
    ]
    if media_types != ["application/json"]:
        raise ContractError(
            "BAD_REQUEST",
            "请求必须使用 application/json。",
            details={"field": "Content-Type"},
        )
