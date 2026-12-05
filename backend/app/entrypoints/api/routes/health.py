from typing import Annotated

from fastapi import APIRouter, Depends

from app.application.schemas.api.health import (
    DatabaseHealthResponse,
    ErrorResponse,
    HealthResponse,
)
from app.application.services.health import HealthService
from app.entrypoints.api.dependencies import get_health_service

router = APIRouter(prefix="/api", tags=["engineering"])


@router.get("/health", response_model=HealthResponse)
async def health() -> HealthResponse:
    return HealthResponse()


@router.get(
    "/health/db",
    response_model=DatabaseHealthResponse,
    responses={503: {"model": ErrorResponse}},
)
async def database_health(
    service: Annotated[HealthService, Depends(get_health_service)],
) -> DatabaseHealthResponse:
    await service.check_database()
    return DatabaseHealthResponse()
