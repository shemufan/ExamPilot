from app.application.ports.overview import OverviewRepository
from app.application.schemas.api.generated import Overview


class OverviewService:
    def __init__(self, repository: OverviewRepository) -> None:
        self.repository = repository

    async def get(self, token_hash: bytes) -> Overview:
        return await self.repository.get(token_hash)
