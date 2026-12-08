from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, Request, Response

from app.application.ports.jobs import JobCommand, JobQuery
from app.application.schemas.api.generated import (
    ErrorResponse,
    IdempotentRequest,
    Job,
    JobList,
    JobReceipt,
)
from app.application.services.jobs import JobService
from app.domain.contract_types import Identifier, JobKind, JobStatus
from app.entrypoints.api.dependencies import (
    SESSION_WRITE_HEADERS,
    AccountSessionRequest,
    get_account_session_request,
    get_csrf_header,
    get_job_service,
    require_same_origin_json,
)

router = APIRouter(prefix="/api/jobs", tags=["P0"])
_READ_ERRORS = {code: {"model": ErrorResponse} for code in (401, 403, 404, 422, 500, 503)}
_WRITE_ERRORS = {**_READ_ERRORS, 400: {"model": ErrorResponse}, 409: {"model": ErrorResponse}}


@router.get("", operation_id="api35", response_model=JobList, responses=_READ_ERRORS)
async def list_jobs(
    response: Response,
    account: Annotated[AccountSessionRequest, Depends(get_account_session_request)],
    service: Annotated[JobService, Depends(get_job_service)],
    job_status: Annotated[JobStatus | None, Query(alias="status")] = None,
    kind: Annotated[JobKind | None, Query()] = None,
    course_id: Annotated[Identifier | None, Query(alias="courseId")] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> JobList:
    filters = JobQuery(job_status, kind, course_id, limit, offset)
    jobs = await service.list(account.token_hash, filters)
    response.headers["Cache-Control"] = "private, no-store"
    return jobs


@router.get("/{jobId}", operation_id="api36", response_model=Job, responses=_READ_ERRORS)
async def get_job(
    job_id: Annotated[Identifier, Path(alias="jobId")],
    response: Response,
    account: Annotated[AccountSessionRequest, Depends(get_account_session_request)],
    service: Annotated[JobService, Depends(get_job_service)],
) -> Job:
    job = await service.get(account.token_hash, job_id)
    response.headers["Cache-Control"] = "private, no-store"
    return job


@router.post(
    "/{jobId}/cancel",
    operation_id="api38",
    response_model=Job,
    responses=_WRITE_ERRORS,
    dependencies=[Depends(require_same_origin_json)],
    openapi_extra=SESSION_WRITE_HEADERS,
)
async def cancel_job(
    job_id: Annotated[Identifier, Path(alias="jobId")],
    payload: IdempotentRequest,
    request: Request,
    response: Response,
    account: Annotated[AccountSessionRequest, Depends(get_account_session_request)],
    csrf: Annotated[str | None, Depends(get_csrf_header)],
    service: Annotated[JobService, Depends(get_job_service)],
) -> Job:
    command = JobCommand(
        account.token_hash, csrf, job_id, payload.idempotency_key, request.state.request_id
    )
    job = await service.cancel(command)
    response.headers["Cache-Control"] = "private, no-store"
    return job


@router.post(
    "/{jobId}/retry",
    operation_id="api37",
    status_code=202,
    response_model=JobReceipt,
    responses={**_WRITE_ERRORS, 429: {"model": ErrorResponse}},
    dependencies=[Depends(require_same_origin_json)],
    openapi_extra=SESSION_WRITE_HEADERS,
)
async def retry_job(
    job_id: Annotated[Identifier, Path(alias="jobId")],
    payload: IdempotentRequest,
    request: Request,
    response: Response,
    account: Annotated[AccountSessionRequest, Depends(get_account_session_request)],
    csrf: Annotated[str | None, Depends(get_csrf_header)],
    service: Annotated[JobService, Depends(get_job_service)],
) -> JobReceipt:
    command = JobCommand(
        account.token_hash, csrf, job_id, payload.idempotency_key, request.state.request_id
    )
    receipt = await service.retry(command)
    response.headers["Cache-Control"] = "private, no-store"
    return receipt
