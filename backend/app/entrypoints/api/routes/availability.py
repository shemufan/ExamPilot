from typing import Annotated

from fastapi import APIRouter, Depends, Response

from app.application.schemas.api.generated import Availability, ErrorResponse
from app.application.services.accounts_courses.availability_read import AvailabilityReadService
from app.entrypoints.api.dependencies import (
    AccountSessionRequest,
    get_account_session_request,
    get_availability_read_service,
)

router = APIRouter(prefix="/api", tags=["P0"])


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
