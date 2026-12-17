from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, Response

from app.application.ports.assessments import AssessmentQuery, AssessmentWrite
from app.application.schemas.api.generated import (
    Assessment,
    AssessmentCreateRequest,
    AssessmentList,
    AssessmentResult,
    AssessmentSummary,
    DeletePreview,
    DeleteResponse,
    ErrorResponse,
    IdempotentRequest,
    JobReceipt,
    MasteryList,
    MasteryMutationResponse,
    QuestionFeedbackRequest,
    QuestionFeedbackResponse,
    SelfAssessmentRequest,
    SubmissionRequest,
)
from app.application.services.assessments_mastery.assessments import AssessmentService
from app.domain.contract_types import AssessmentKind, AssessmentStatus, Identifier
from app.entrypoints.api.dependencies import (
    SESSION_WRITE_HEADERS,
    AccountSessionRequest,
    DeleteHeaders,
    get_account_session_request,
    get_assessment_service,
    get_csrf_header,
    get_delete_headers,
    require_same_origin,
    require_same_origin_json,
)


def no_store(response: Response) -> None:
    response.headers["Cache-Control"] = "private, no-store"


router = APIRouter(prefix="/api", tags=["P0"], dependencies=[Depends(no_store)])
_READ_ERRORS = {code: {"model": ErrorResponse} for code in (401, 403, 404, 422, 500, 503)}
_WRITE_ERRORS = {**_READ_ERRORS, 400: {"model": ErrorResponse}, 409: {"model": ErrorResponse}}
_JSON_WRITE = {
    "dependencies": [Depends(require_same_origin_json)],
    "openapi_extra": SESSION_WRITE_HEADERS,
    "responses": _WRITE_ERRORS,
}

Account = Annotated[AccountSessionRequest, Depends(get_account_session_request)]
Service = Annotated[AssessmentService, Depends(get_assessment_service)]
CourseId = Annotated[Identifier, Path(alias="courseId")]
AssessmentId = Annotated[Identifier, Path(alias="assessmentId")]
ResourceId = Annotated[Identifier, Path(alias="id")]


def get_write_auth(
    account: Account, csrf: Annotated[str | None, Depends(get_csrf_header)]
) -> AssessmentWrite:
    return AssessmentWrite(account.token_hash, csrf)


WriteAuth = Annotated[AssessmentWrite, Depends(get_write_auth)]


@router.post(
    "/courses/{courseId}/assessments",
    operation_id="api27",
    status_code=202,
    response_model=JobReceipt,
    **_JSON_WRITE,
)
async def create_assessment(
    course_id: CourseId, payload: AssessmentCreateRequest, auth: WriteAuth, service: Service
) -> JobReceipt:
    return await service.create(auth, course_id, payload)


@router.get(
    "/courses/{courseId}/assessments",
    operation_id="api28",
    response_model=AssessmentList,
    responses=_READ_ERRORS,
)
async def list_assessments(
    course_id: CourseId,
    account: Account,
    service: Service,
    kind: Annotated[AssessmentKind | None, Query()] = None,
    assessment_status: Annotated[AssessmentStatus | None, Query(alias="status")] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> AssessmentList:
    filters = AssessmentQuery(kind=kind, status=assessment_status, limit=limit, offset=offset)
    return await service.list(account.token_hash, course_id, filters)


@router.get(
    "/assessments/{assessmentId}",
    operation_id="api29",
    response_model=Assessment,
    responses=_READ_ERRORS,
)
async def get_assessment(
    assessment_id: AssessmentId, account: Account, service: Service
) -> Assessment:
    return await service.get(account.token_hash, assessment_id)


@router.post(
    "/assessments/{assessmentId}/submissions",
    operation_id="api30",
    response_model=AssessmentResult,
    **_JSON_WRITE,
)
async def submit_assessment(
    assessment_id: AssessmentId, payload: SubmissionRequest, auth: WriteAuth, service: Service
) -> AssessmentResult:
    return await service.submit(auth, assessment_id, payload)


@router.get(
    "/assessments/{assessmentId}/results",
    operation_id="api31",
    response_model=AssessmentResult,
    responses={**_READ_ERRORS, 409: {"model": ErrorResponse}},
)
async def get_results(
    assessment_id: AssessmentId, account: Account, service: Service
) -> AssessmentResult:
    return await service.results(account.token_hash, assessment_id)


@router.post(
    "/assessments/{assessmentId}/questions/{questionId}/feedback",
    operation_id="api32",
    response_model=QuestionFeedbackResponse,
    **_JSON_WRITE,
)
async def create_feedback(
    assessment_id: AssessmentId,
    question_id: Annotated[Identifier, Path(alias="questionId")],
    payload: QuestionFeedbackRequest,
    auth: WriteAuth,
    service: Service,
) -> QuestionFeedbackResponse:
    return await service.feedback(auth, assessment_id, question_id, payload)


@router.get(
    "/courses/{courseId}/mastery",
    operation_id="api33",
    response_model=MasteryList,
    responses=_READ_ERRORS,
)
async def list_mastery(course_id: CourseId, account: Account, service: Service) -> MasteryList:
    return await service.mastery(account.token_hash, course_id)


@router.put(
    "/knowledge-points/{id}/self-assessment",
    operation_id="api34",
    response_model=MasteryMutationResponse,
    **_JSON_WRITE,
)
async def save_self_assessment(
    point_id: ResourceId, payload: SelfAssessmentRequest, auth: WriteAuth, service: Service
) -> MasteryMutationResponse:
    return await service.self_assessment(auth, point_id, payload)


@router.get(
    "/assessments/{assessmentId}/submissions/{id}/delete-preview",
    operation_id="api57",
    response_model=DeletePreview,
    responses=_READ_ERRORS,
)
async def preview_submission_delete(
    assessment_id: AssessmentId,
    submission_id: ResourceId,
    account: Account,
    service: Service,
) -> DeletePreview:
    return await service.preview_delete(account.token_hash, assessment_id, submission_id)


@router.delete(
    "/assessments/{assessmentId}/submissions/{id}",
    operation_id="api58",
    response_model=DeleteResponse,
    dependencies=[Depends(require_same_origin)],
    responses=_WRITE_ERRORS,
    openapi_extra=SESSION_WRITE_HEADERS,
)
async def delete_submission(
    assessment_id: AssessmentId,
    submission_id: ResourceId,
    auth: WriteAuth,
    headers: Annotated[DeleteHeaders, Depends(get_delete_headers)],
    service: Service,
) -> DeleteResponse:
    return await service.delete(
        auth, assessment_id, submission_id, headers.delete_token, headers.idempotency_key
    )


@router.post(
    "/assessments/{assessmentId}/retakes",
    operation_id="api66",
    response_model=AssessmentSummary,
    **_JSON_WRITE,
)
async def retake_assessment(
    assessment_id: AssessmentId, payload: IdempotentRequest, auth: WriteAuth, service: Service
) -> AssessmentSummary:
    return await service.retake(auth, assessment_id, payload.idempotency_key)
