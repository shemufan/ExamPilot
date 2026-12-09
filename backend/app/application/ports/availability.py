from typing import Protocol

from app.application.schemas.api.generated import (
    Availability,
    AvailabilityMutationResponse,
    AvailabilityPutRequest,
)


class AvailabilityReadRepository(Protocol):
    async def get_availability(self, token_hash: bytes) -> Availability | None: ...


class AvailabilityWriteRepository(Protocol):
    async def replace_availability(
        self, token_hash: bytes, csrf_token: str | None, payload: AvailabilityPutRequest
    ) -> AvailabilityMutationResponse: ...
