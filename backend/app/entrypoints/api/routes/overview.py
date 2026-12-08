from typing import Annotated

from fastapi import APIRouter, Depends, Response

from app.application.schemas.api.generated import ErrorResponse, Overview
from app.application.services.overview import OverviewService
from app.entrypoints.api.dependencies import (
    AccountSessionRequest,
    get_account_session_request,
    get_overview_service,
)

router = APIRouter(prefix="/api", tags=["P0"])


@router.get(
    "/overview",
    operation_id="api07",
    response_model=Overview,
    responses={code: {"model": ErrorResponse} for code in (401, 403, 500, 503)},
)
async def get_overview(
    response: Response,
    account: Annotated[AccountSessionRequest, Depends(get_account_session_request)],
    service: Annotated[OverviewService, Depends(get_overview_service)],
) -> Overview:
    overview = await service.get(account.token_hash)
    response.headers["Cache-Control"] = "private, no-store"
    return overview
