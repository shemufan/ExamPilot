import re
from datetime import date, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Response
from pydantic import Field, field_validator

from app.application.schemas.api.generated import (
    Availability,
    AvailabilityMutationResponse,
    AvailabilityPutRequest,
    DateOverride,
    ErrorResponse,
)
from app.application.services.accounts_courses.availability_read import AvailabilityReadService
from app.application.services.accounts_courses.availability_write import AvailabilityWriteService
from app.entrypoints.api.dependencies import (
    SESSION_WRITE_HEADERS,
    AccountSessionRequest,
    get_account_session_request,
    get_availability_read_service,
    get_availability_write_service,
    get_csrf_header,
    require_same_origin_json,
)

router = APIRouter(prefix="/api", tags=["P0"])
_PLANNING_START = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:00(?:Z|[+-](?:[01]\d|2[0-3]):[0-5]\d)")
_OVERRIDE_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")


class DateOverrideBody(DateOverride):
    @field_validator("date", mode="before")
    @classmethod
    def parse_date(cls, value: object) -> object:
        if isinstance(value, str):
            if not _OVERRIDE_DATE.fullmatch(value):
                raise ValueError("Expected a YYYY-MM-DD date")
            return date.fromisoformat(value)
        return value


class AvailabilityPutBody(AvailabilityPutRequest):
    date_overrides: Annotated[list[DateOverrideBody], Field(min_length=0, max_length=90)] = Field(
        alias="dateOverrides"
    )

    @field_validator("planning_start_at", mode="before")
    @classmethod
    def parse_planning_start(cls, value: object) -> object:
        if isinstance(value, str):
            if not _PLANNING_START.fullmatch(value):
                raise ValueError("Expected a whole-minute RFC 3339 timestamp with a time zone")
            return datetime.fromisoformat(value)
        return value


@router.get(
    "/availability",
    operation_id="api12",
    response_model=Availability,
    responses={code: {"model": ErrorResponse} for code in (401, 403, 500, 503)},
)
async def get_availability(
    response: Response,
    account_session: Annotated[AccountSessionRequest, Depends(get_account_session_request)],
    service: Annotated[AvailabilityReadService, Depends(get_availability_read_service)],
) -> Availability:
    availability = await service.get(account_session.token_hash)
    response.headers["Cache-Control"] = "no-store"
    return availability


@router.put(
    "/availability",
    operation_id="api13",
    response_model=AvailabilityMutationResponse,
    dependencies=[Depends(require_same_origin_json)],
    responses={code: {"model": ErrorResponse} for code in (400, 401, 403, 409, 422, 500, 503)},
    openapi_extra=SESSION_WRITE_HEADERS,
)
async def save_availability(
    payload: AvailabilityPutBody,
    response: Response,
    account_session: Annotated[AccountSessionRequest, Depends(get_account_session_request)],
    csrf_token: Annotated[str | None, Depends(get_csrf_header)],
    service: Annotated[AvailabilityWriteService, Depends(get_availability_write_service)],
) -> AvailabilityMutationResponse:
    result = await service.replace(account_session.token_hash, csrf_token, payload)
    response.headers["Cache-Control"] = "no-store"
    return result
