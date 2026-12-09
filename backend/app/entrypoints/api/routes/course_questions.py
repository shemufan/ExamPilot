from typing import Annotated

from fastapi import APIRouter, Depends, Path, Response

from app.application.schemas.api.generated import (
    CourseQuestion,
    CourseQuestionRequest,
    ErrorResponse,
    JobReceipt,
)
from app.application.services.materials_knowledge.course_questions import CourseQuestionService
from app.domain.contract_types import Identifier
from app.entrypoints.api.dependencies import (
    SESSION_WRITE_HEADERS,
    AccountSessionRequest,
    get_account_session_request,
    get_course_question_service,
    get_csrf_header,
    require_same_origin_json,
)


def no_store(response: Response) -> None:
    response.headers["Cache-Control"] = "private, no-store"


router = APIRouter(prefix="/api", tags=["P1"], dependencies=[Depends(no_store)])
_READ_ERRORS = {code: {"model": ErrorResponse} for code in (401, 403, 404, 422, 500, 503)}
_WRITE_ERRORS = {**_READ_ERRORS, 400: {"model": ErrorResponse}, 409: {"model": ErrorResponse}}

Account = Annotated[AccountSessionRequest, Depends(get_account_session_request)]
Service = Annotated[CourseQuestionService, Depends(get_course_question_service)]


@router.post(
    "/courses/{courseId}/questions",
    operation_id="api51",
    status_code=202,
    response_model=JobReceipt,
    dependencies=[Depends(require_same_origin_json)],
    openapi_extra=SESSION_WRITE_HEADERS,
    responses=_WRITE_ERRORS,
)
async def create_course_question(
    course_id: Annotated[Identifier, Path(alias="courseId")],
    payload: CourseQuestionRequest,
    account: Account,
    csrf: Annotated[str | None, Depends(get_csrf_header)],
    service: Service,
) -> JobReceipt:
    return await service.create(account.token_hash, csrf, course_id, payload)


@router.get(
    "/course-questions/{id}",
    operation_id="api52",
    response_model=CourseQuestion,
    responses=_READ_ERRORS,
)
async def get_course_question(
    question_id: Annotated[Identifier, Path(alias="id")],
    account: Account,
    service: Service,
) -> CourseQuestion:
    return await service.get(account.token_hash, question_id)
