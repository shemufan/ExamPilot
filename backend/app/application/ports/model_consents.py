from typing import Protocol

from app.application.schemas.api.generated import ConsentCreateRequest, ConsentList, ModelConsent
from app.domain.contract_types import ConsentPurpose, ConsentStatus


class ModelConsentRepository(Protocol):
    async def create_consent(
        self,
        token_hash: bytes,
        csrf_token: str | None,
        payload: ConsentCreateRequest,
        request_hash: bytes,
    ) -> ModelConsent: ...

    async def list_consents(
        self, token_hash: bytes, status: ConsentStatus | None, limit: int, offset: int
    ) -> ConsentList: ...

    async def revoke_consent(
        self,
        token_hash: bytes,
        csrf_token: str | None,
        consent_id: str,
        purpose: ConsentPurpose | None = None,
    ) -> None: ...
