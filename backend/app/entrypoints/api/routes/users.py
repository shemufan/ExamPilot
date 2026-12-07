from typing import Annotated

from fastapi import APIRouter, Depends, status

from app.application.schemas.api.generated import ErrorResponse, RegisterRequest, User
from app.application.services.accounts_courses.registration import RegistrationService
from app.entrypoints.api.dependencies import get_registration_service, require_same_origin_json

router = APIRouter(prefix="/api", tags=["P0"])


@router.post(
    "/users",
    operation_id="api01",
    status_code=status.HTTP_201_CREATED,
    response_model=User,
    dependencies=[Depends(require_same_origin_json)],
    responses={code: {"model": ErrorResponse} for code in (400, 403, 409, 422, 500, 503)},
    openapi_extra={
        "parameters": [
            {"name": "Origin", "in": "header", "required": True, "schema": {"type": "string"}}
        ]
    },
)
async def register_user(
    payload: RegisterRequest,
    service: Annotated[RegistrationService, Depends(get_registration_service)],
) -> User:
    return await service.register(payload)
