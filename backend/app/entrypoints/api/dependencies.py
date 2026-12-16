from dataclasses import dataclass, field
from ipaddress import IPv6Address, ip_address
from typing import Annotated

from fastapi import Header, Request, Response, Security
from fastapi.security import APIKeyCookie

from app.application.errors import ContractError
from app.application.services.accounts_courses.account_session import AccountSessionService
from app.application.services.accounts_courses.availability_read import AvailabilityReadService
from app.application.services.accounts_courses.availability_write import AvailabilityWriteService
from app.application.services.accounts_courses.course_creation import CourseCreationService
from app.application.services.accounts_courses.course_delete import CourseDeleteService
from app.application.services.accounts_courses.course_delete_preview import (
    CourseDeletePreviewService,
)
from app.application.services.accounts_courses.course_detail import CourseDetailService
from app.application.services.accounts_courses.course_listing import CourseListingService
from app.application.services.accounts_courses.course_update import CourseUpdateService
from app.application.services.accounts_courses.login import LoginService
from app.application.services.accounts_courses.preferences import PreferencesService
from app.application.services.accounts_courses.registration import RegistrationService
from app.application.services.assessments_mastery.assessments import AssessmentService
from app.application.services.health import HealthService
from app.application.services.jobs import JobService
from app.application.services.materials_knowledge.course_questions import CourseQuestionService
from app.application.services.materials_knowledge.material_notes import MaterialNoteService
from app.application.services.materials_knowledge.materials import MaterialService
from app.application.services.model_consents import ModelConsentService
from app.application.services.overview import OverviewService
from app.application.services.plans_execution.plans import PlanService
from app.domain.contract_types import IdempotencyKey
from app.domain.delete_previews import DELETE_PREVIEW_MAX_TOKEN_LENGTH
from app.domain.sessions import hash_session_token, is_session_token

SESSION_COOKIE_NAME = "ep_session"
SESSION_COOKIE_PATH = "/api"
SESSION_WRITE_HEADERS = {
    "parameters": [
        {"name": name, "in": "header", "required": True, "schema": {"type": "string"}}
        for name in ("Origin", "X-CSRF-Token")
    ]
}

_session_cookie = APIKeyCookie(
    name=SESSION_COOKIE_NAME, scheme_name="SessionCookie", auto_error=False
)


@dataclass(frozen=True)
class AccountSessionRequest:
    token_hash: bytes = field(repr=False)
    secure_cookie: bool


@dataclass(frozen=True)
class DeleteHeaders:
    delete_token: str = field(repr=False)
    idempotency_key: str


def get_health_service(request: Request) -> HealthService:
    return request.app.state.runtime.health


def get_registration_service(request: Request) -> RegistrationService:
    return request.app.state.runtime.registration


def get_login_service(request: Request) -> LoginService:
    return request.app.state.runtime.login


def get_account_session_service(request: Request) -> AccountSessionService:
    return request.app.state.runtime.account_session


def get_availability_read_service(request: Request) -> AvailabilityReadService:
    return request.app.state.runtime.availability_read


def get_availability_write_service(request: Request) -> AvailabilityWriteService:
    return request.app.state.runtime.availability_write


def get_preferences_service(request: Request) -> PreferencesService:
    return request.app.state.runtime.preferences


def get_course_creation_service(request: Request) -> CourseCreationService:
    return request.app.state.runtime.course_creation


def get_course_delete_service(request: Request) -> CourseDeleteService:
    return request.app.state.runtime.course_delete


def get_course_delete_preview_service(request: Request) -> CourseDeletePreviewService:
    return request.app.state.runtime.course_delete_preview


def get_course_detail_service(request: Request) -> CourseDetailService:
    return request.app.state.runtime.course_detail


def get_course_listing_service(request: Request) -> CourseListingService:
    return request.app.state.runtime.course_listing


def get_course_update_service(request: Request) -> CourseUpdateService:
    return request.app.state.runtime.course_update


def get_model_consent_service(request: Request) -> ModelConsentService:
    return request.app.state.runtime.model_consents


def get_material_service(request: Request) -> MaterialService:
    return request.app.state.runtime.materials


def get_material_note_service(request: Request) -> MaterialNoteService:
    return request.app.state.runtime.material_notes


def get_course_question_service(request: Request) -> CourseQuestionService:
    return request.app.state.runtime.course_questions


def get_job_service(request: Request) -> JobService:
    return request.app.state.runtime.jobs


def get_assessment_service(request: Request) -> AssessmentService:
    return request.app.state.runtime.assessments


def get_plan_service(request: Request) -> PlanService:
    return request.app.state.runtime.plans


def get_overview_service(request: Request) -> OverviewService:
    return request.app.state.runtime.overview


def session_cookie_secure(request: Request) -> bool:
    if request.url.scheme == "https":
        return True
    if (
        request.app.state.runtime.settings.app_env == "development"
        and request.url.scheme == "http"
        and request.url.hostname in {"localhost", "127.0.0.1", "::1"}
    ):
        return False
    raise ContractError("FORBIDDEN", "账号会话必须使用 HTTPS。")


async def get_account_session_request(
    request: Request, token: Annotated[str | None, Security(_session_cookie)]
) -> AccountSessionRequest:
    secure = session_cookie_secure(request)
    if token is None or not is_session_token(token):
        raise ContractError("UNAUTHENTICATED", "请重新登录。")
    return AccountSessionRequest(hash_session_token(token), secure)


async def get_csrf_header(request: Request) -> str | None:
    values = request.headers.getlist("x-csrf-token")
    return values[0] if len(values) == 1 else None


async def get_delete_headers(
    request: Request,
    delete_token: Annotated[
        str,
        Header(alias="X-Delete-Token", min_length=1, max_length=DELETE_PREVIEW_MAX_TOKEN_LENGTH),
    ],
    idempotency_key: Annotated[IdempotencyKey, Header(alias="Idempotency-Key")],
) -> DeleteHeaders:
    for name in ("X-Delete-Token", "Idempotency-Key"):
        if len(request.headers.getlist(name)) != 1:
            raise ContractError("BAD_REQUEST", "请求头只能提供一次。", details={"field": name})
    return DeleteHeaders(delete_token, idempotency_key)


def clear_session_cookie(response: Response, secure: bool) -> None:
    response.delete_cookie(
        SESSION_COOKIE_NAME, path=SESSION_COOKIE_PATH, secure=secure, httponly=True, samesite="lax"
    )
    response.headers["Cache-Control"] = "no-store"


async def get_login_client_ip(request: Request) -> str:
    try:
        address = ip_address(request.client.host if request.client else "")
    except ValueError:
        raise ContractError("BAD_REQUEST", "无法识别请求来源 IP。") from None
    if isinstance(address, IPv6Address) and address.ipv4_mapped is not None:
        return str(address.ipv4_mapped)
    return address.compressed.split("%", 1)[0]


async def require_same_origin(request: Request) -> None:
    scheme = request.url.scheme
    default_port = ":443" if scheme == "https" else ":80"
    authority = request.url.netloc.lower().removesuffix(default_port)
    if request.headers.getlist("origin") != [f"{scheme}://{authority}"]:
        raise ContractError("FORBIDDEN", "请求必须来自应用同源。", details={"field": "Origin"})


async def require_same_origin_json(request: Request) -> None:
    await require_same_origin(request)
    media_types = [
        value.partition(";")[0].strip().lower() for value in request.headers.getlist("content-type")
    ]
    if media_types != ["application/json"]:
        raise ContractError(
            "BAD_REQUEST",
            "请求必须使用 application/json。",
            details={"field": "Content-Type"},
        )


def get_resource_revision(
    request: Request, if_match: Annotated[str, Header(alias="If-Match", pattern=r'^"[1-9][0-9]*"$')]
) -> int:
    if request.headers.getlist("if-match") != [if_match]:
        raise ContractError("BAD_REQUEST", "If-Match 请求头只能提供一次。")
    try:
        return int(if_match[1:-1])
    except ValueError:
        raise ContractError("INVALID_INPUT", "If-Match 版本号超出支持范围。") from None
