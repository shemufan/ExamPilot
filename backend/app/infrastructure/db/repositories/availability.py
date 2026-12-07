import json
from datetime import UTC

from sqlalchemy.exc import InterfaceError, OperationalError
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.application.errors import ContractError
from app.application.schemas.api.generated import Availability
from app.infrastructure.db.models.availability import AvailabilityRow
from app.infrastructure.db.repositories.account_sessions import (
    lock_active_session,
    refresh_idle_expiration,
)


class PostgresAvailabilityRepository:
    def __init__(self, sessions: async_sessionmaker) -> None:
        self.sessions = sessions

    async def get_availability(self, token_hash: bytes) -> Availability | None:
        try:
            async with self.sessions.begin() as database:
                current_session, now = await lock_active_session(database, token_hash)
                row = await database.get(AvailabilityRow, current_session.user_id)
                refresh_idle_expiration(current_session, now)
                if row is None:
                    return None
                return Availability.model_validate_json(
                    json.dumps(
                        {
                            "revision": row.revision,
                            "timezone": row.timezone,
                            "planningStartAt": row.planning_start_at.astimezone(UTC).isoformat(),
                            "dailyLimitMinutes": row.daily_limit_minutes,
                            "weeklySlots": row.weekly_slots,
                            "dateOverrides": row.date_overrides,
                        }
                    )
                )
        except (InterfaceError, OperationalError):
            raise ContractError("SERVICE_UNAVAILABLE", "数据库暂不可用。", True) from None
