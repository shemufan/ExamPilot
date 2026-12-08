from typing import Protocol

from app.application.schemas.api.generated import Overview


class OverviewRepository(Protocol):
    async def get(self, token_hash: bytes) -> Overview: ...
