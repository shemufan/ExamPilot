from typing import Protocol

from app.application.schemas.api.generated import Availability


class AvailabilityReadRepository(Protocol):
    async def get_availability(self, token_hash: bytes) -> Availability | None: ...
