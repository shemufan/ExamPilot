from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, Response, status

from app.application.schemas.api.generated import (
    ConsentCreateRequest,
    ConsentList,
    ErrorResponse,
    ModelConsent,
)
from app.application.services.model_consents import ModelConsentService
from app.domain.contract_types import ConsentPurpose, ConsentStatus, Identifier
from app.entrypoints.api.dependencies import (
    SESSION_WRITE_HEADERS,
    AccountSessionRequest,
    get_account_session_request,
    get_csrf_header,
    get_model_consent_service,
    require_same_origin,
    require_same_origin_json,
)

router = APIRouter(prefix="/api", tags=["P0"])


@router.post(
    "/model-consents",
    operation_id="api14",
    status_code=status.HTTP_201_CREATED,
    response_model=ModelConsent,
    dependencies=[Depends(require_same_origin_json)],
    responses={code: {"model": ErrorResponse} for code in (400, 401, 403, 404, 409, 422, 500, 503)},
    openapi_extra=SESSION_WRITE_HEADERS,
)
async def create_model_consent(
    payload: ConsentCreateRequest,
    response: Response,
    account_session: Annotated[AccountSessionRequest, Depends(get_account_session_request)],
    csrf_token: Annotated[str | None, Depends(get_csrf_header)],
    service: Annotated[ModelConsentService, Depends(get_model_consent_service)],
) -> ModelConsent:
    consent = await service.create(account_session.token_hash, csrf_token, payload)
    response.headers["Cache-Control"] = "no-store"
    return consent


@router.get(
    "/model-consents",
    operation_id="api15",
    response_model=ConsentList,
    responses={code: {"model": ErrorResponse} for code in (401, 403, 422, 500, 503)},
)
async def list_model_consents(
    response: Response,
    account_session: Annotated[AccountSessionRequest, Depends(get_account_session_request)],
    service: Annotated[ModelConsentService, Depends(get_model_consent_service)],
    status: Annotated[ConsentStatus | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> ConsentList:
    consents = await service.list(account_session.token_hash, status, limit, offset)
    response.headers["Cache-Control"] = "no-store"
    return consents


@router.delete(
    "/model-consents/{id}",
    operation_id="api16",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    dependencies=[Depends(require_same_origin)],
    responses={code: {"model": ErrorResponse} for code in (401, 403, 404, 422, 500, 503)},
    openapi_extra=SESSION_WRITE_HEADERS,
)
async def revoke_model_consent(
    consent_id: Annotated[Identifier, Path(alias="id")],
    account_session: Annotated[AccountSessionRequest, Depends(get_account_session_request)],
    csrf_token: Annotated[str | None, Depends(get_csrf_header)],
    service: Annotated[ModelConsentService, Depends(get_model_consent_service)],
    purpose: Annotated[ConsentPurpose | None, Query()] = None,
) -> Response:
    await service.revoke(account_session.token_hash, csrf_token, consent_id, purpose)
    return Response(status_code=204, headers={"Cache-Control": "no-store"})
