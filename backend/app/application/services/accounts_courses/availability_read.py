from app.application.ports.availability import AvailabilityReadRepository
from app.application.schemas.api.generated import Availability


class AvailabilityReadService:
    def __init__(self, availability: AvailabilityReadRepository) -> None:
        self.availability = availability

    async def get(self, token_hash: bytes) -> Availability:
        availability = await self.availability.get_availability(token_hash)
        if availability is not None:
            return availability
        return Availability(
            revision=0,
            timezone="Asia/Shanghai",
            planning_start_at=None,
            daily_limit_minutes=0,
            weekly_slots=[],
            date_overrides=[],
        )
