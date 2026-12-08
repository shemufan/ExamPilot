import re
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Path, Response, status
from pydantic import field_validator

from app.application.schemas.api.generated import (
    Course,
    CourseCreateRequest,
    CourseList,
    CourseMutationResponse,
    CoursePatchRequest,
    DeletePreview,
    DeleteResponse,
    DiagnosticDecisionRequest,
    DiagnosticDecisionResponse,
    ErrorResponse,
)
from app.application.services.accounts_courses.course_creation import CourseCreationService
from app.application.services.accounts_courses.course_delete import CourseDeleteService
from app.application.services.accounts_courses.course_delete_preview import (
    CourseDeletePreviewService,
)
from app.application.services.accounts_courses.course_detail import CourseDetailService
from app.application.services.accounts_courses.course_listing import CourseListingService
from app.application.services.accounts_courses.course_update import CourseUpdateService
from app.domain.contract_types import Identifier
from app.entrypoints.api.dependencies import (
    SESSION_WRITE_HEADERS,
    AccountSessionRequest,
    DeleteHeaders,
    get_account_session_request,
    get_course_creation_service,
    get_course_delete_preview_service,
    get_course_delete_service,
    get_course_detail_service,
    get_course_listing_service,
    get_course_update_service,
    get_csrf_header,
    get_delete_headers,
    require_same_origin,
    require_same_origin_json,
)

router = APIRouter(prefix="/api", tags=["P0"])
_EXAM_TIMESTAMP = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:00(?:Z|[+-](?:[01]\d|2[0-3]):[0-5]\d)")


def _parse_exam_at(value: object) -> object:
    # FastAPI passes a decoded JSON string to the strict datetime field.
    if isinstance(value, str):
        if not _EXAM_TIMESTAMP.fullmatch(value):
            raise ValueError("Expected a whole-minute RFC 3339 timestamp with a time zone")
        return datetime.fromisoformat(value)
    return value


class CourseCreateBody(CourseCreateRequest):
    parse_exam_at = field_validator("exam_at", mode="before")(_parse_exam_at)


class CoursePatchBody(CoursePatchRequest):
    parse_exam_at = field_validator("exam_at", mode="before")(_parse_exam_at)


@router.get(
    "/courses",
    operation_id="api08",
    response_model=CourseList,
    responses={code: {"model": ErrorResponse} for code in (401, 403, 500, 503)},
)
async def list_courses(
    response: Response,
    account_session: Annotated[AccountSessionRequest, Depends(get_account_session_request)],
    service: Annotated[CourseListingService, Depends(get_course_listing_service)],
) -> CourseList:
    courses = await service.list_courses(account_session.token_hash)
    response.headers["Cache-Control"] = "no-store"
    return courses


@router.post(
    "/courses",
    operation_id="api09",
    status_code=status.HTTP_201_CREATED,
    response_model=Course,
    dependencies=[Depends(require_same_origin_json)],
    responses={code: {"model": ErrorResponse} for code in (400, 401, 403, 409, 422, 500, 503)},
    openapi_extra=SESSION_WRITE_HEADERS,
)
async def create_course(
    payload: CourseCreateBody,
    response: Response,
    account_session: Annotated[AccountSessionRequest, Depends(get_account_session_request)],
    csrf_token: Annotated[str | None, Depends(get_csrf_header)],
    service: Annotated[CourseCreationService, Depends(get_course_creation_service)],
) -> Course:
    course = await service.create(account_session.token_hash, csrf_token, payload)
    response.headers["Cache-Control"] = "no-store"
    return course


@router.get(
    "/courses/{courseId}",
    operation_id="api10",
    response_model=Course,
    responses={code: {"model": ErrorResponse} for code in (401, 403, 404, 422, 500, 503)},
)
async def get_course(
    course_id: Annotated[Identifier, Path(alias="courseId")],
    response: Response,
    account_session: Annotated[AccountSessionRequest, Depends(get_account_session_request)],
    service: Annotated[CourseDetailService, Depends(get_course_detail_service)],
) -> Course:
    course = await service.get_course(account_session.token_hash, course_id)
    response.headers["Cache-Control"] = "no-store"
    return course


@router.patch(
    "/courses/{courseId}",
    operation_id="api11",
    response_model=CourseMutationResponse,
    dependencies=[Depends(require_same_origin_json)],
    responses={code: {"model": ErrorResponse} for code in (400, 401, 403, 404, 409, 422, 500, 503)},
    openapi_extra=SESSION_WRITE_HEADERS,
)
async def update_course(
    course_id: Annotated[Identifier, Path(alias="courseId")],
    payload: CoursePatchBody,
    response: Response,
    account_session: Annotated[AccountSessionRequest, Depends(get_account_session_request)],
    csrf_token: Annotated[str | None, Depends(get_csrf_header)],
    service: Annotated[CourseUpdateService, Depends(get_course_update_service)],
) -> CourseMutationResponse:
    result = await service.update(account_session.token_hash, csrf_token, course_id, payload)
    response.headers["Cache-Control"] = "no-store"
    return result


@router.put(
    "/courses/{courseId}/diagnostic-decision",
    operation_id="api26",
    response_model=DiagnosticDecisionResponse,
    dependencies=[Depends(require_same_origin_json)],
    responses={code: {"model": ErrorResponse} for code in (400, 401, 403, 404, 409, 422, 500, 503)},
    openapi_extra=SESSION_WRITE_HEADERS,
)
async def update_diagnostic_decision(
    course_id: Annotated[Identifier, Path(alias="courseId")],
    payload: DiagnosticDecisionRequest,
    response: Response,
    account_session: Annotated[AccountSessionRequest, Depends(get_account_session_request)],
    csrf_token: Annotated[str | None, Depends(get_csrf_header)],
    service: Annotated[CourseUpdateService, Depends(get_course_update_service)],
) -> DiagnosticDecisionResponse:
    result = await service.update_diagnostic_decision(
        account_session.token_hash, csrf_token, course_id, payload
    )
    response.headers["Cache-Control"] = "no-store"
    return result


@router.get(
    "/courses/{courseId}/delete-preview",
    operation_id="api53",
    response_model=DeletePreview,
    responses={code: {"model": ErrorResponse} for code in (401, 403, 404, 422, 500, 503)},
)
async def preview_course_deletion(
    course_id: Annotated[Identifier, Path(alias="courseId")],
    response: Response,
    account_session: Annotated[AccountSessionRequest, Depends(get_account_session_request)],
    service: Annotated[CourseDeletePreviewService, Depends(get_course_delete_preview_service)],
) -> DeletePreview:
    preview = await service.preview(account_session.token_hash, course_id)
    response.headers["Cache-Control"] = "no-store"
    return preview


@router.delete(
    "/courses/{courseId}",
    operation_id="api54",
    response_model=DeleteResponse,
    dependencies=[Depends(require_same_origin)],
    responses={code: {"model": ErrorResponse} for code in (400, 401, 403, 404, 409, 422, 500, 503)},
    openapi_extra=SESSION_WRITE_HEADERS,
)
async def delete_course(
    course_id: Annotated[Identifier, Path(alias="courseId")],
    response: Response,
    account_session: Annotated[AccountSessionRequest, Depends(get_account_session_request)],
    csrf_token: Annotated[str | None, Depends(get_csrf_header)],
    headers: Annotated[DeleteHeaders, Depends(get_delete_headers)],
    service: Annotated[CourseDeleteService, Depends(get_course_delete_service)],
) -> DeleteResponse:
    result = await service.delete(
        account_session.token_hash,
        csrf_token,
        course_id,
        headers.delete_token,
        headers.idempotency_key,
    )
    response.headers["Cache-Control"] = "no-store"
    return result
