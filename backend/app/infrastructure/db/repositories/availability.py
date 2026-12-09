import json
from datetime import UTC

from sqlalchemy.exc import InterfaceError, OperationalError
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.application.errors import ContractError
from app.application.schemas.api.generated import (
    Availability,
    AvailabilityMutationResponse,
    AvailabilityPutRequest,
)
from app.infrastructure.db.models.availability import AvailabilityRow
from app.infrastructure.db.repositories.account_sessions import (
    check_csrf,
    lock_account_for_session,
    lock_active_session,
    refresh_idle_expiration,
)
from app.infrastructure.db.repositories.plan_data import active_version, load_scope, task_progress
from app.infrastructure.db.repositories.plan_impact import (
    availability_plan_impact,
    planning_input_impact,
)
from app.infrastructure.db.repositories.plans import current_plan_tasks


def _availability_from_row(row: AvailabilityRow) -> Availability:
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


class PostgresAvailabilityRepository:
    def __init__(self, sessions: async_sessionmaker) -> None:
        self.sessions = sessions

    async def get_availability(self, token_hash: bytes) -> Availability | None:
        try:
            async with self.sessions.begin() as database:
                current_session, now = await lock_active_session(database, token_hash)
                row = await database.get(AvailabilityRow, current_session.user_id)
                refresh_idle_expiration(current_session, now)
                return _availability_from_row(row) if row is not None else None
        except (InterfaceError, OperationalError):
            raise ContractError("SERVICE_UNAVAILABLE", "数据库暂不可用。", True) from None

    async def replace_availability(
        self, token_hash: bytes, csrf_token: str | None, payload: AvailabilityPutRequest
    ) -> AvailabilityMutationResponse:
        fields = {
            "timezone": payload.timezone,
            "planning_start_at": payload.planning_start_at,
            "daily_limit_minutes": payload.daily_limit_minutes,
            "weekly_slots": [slot.model_dump(mode="json") for slot in payload.weekly_slots],
            "date_overrides": [item.model_dump(mode="json") for item in payload.date_overrides],
        }
        try:
            async with self.sessions.begin() as database:
                user = await lock_account_for_session(database, token_hash)
                current_session, now = await lock_active_session(database, token_hash)
                check_csrf(current_session, csrf_token)

                row = await database.get(AvailabilityRow, user.id, with_for_update=True)
                revision = row.revision if row is not None else 0
                if revision != payload.revision:
                    raise ContractError(
                        "VERSION_CONFLICT",
                        "可用学习时间已更新，请刷新后重试。",
                        details={"expectedRevision": payload.revision, "currentRevision": revision},
                    )
                impact = planning_input_impact()
                if row is None or any(
                    getattr(row, field) != value for field, value in fields.items()
                ):
                    plan = await active_version(database, user.id)
                    before = []
                    if plan is not None:
                        progress = await task_progress(database, user.id)
                        scope = await load_scope(database, user.id, plan.course_ids)
                        try:
                            before = await current_plan_tasks(database, plan, progress, scope, now)
                        except ContractError as error:
                            # An older configuration can contain a nonexistent local time.
                            if error.code != "INVALID_INPUT":
                                raise
                    if row is None:
                        row = AvailabilityRow(user_id=user.id, revision=1, **fields)
                        database.add(row)
                    else:
                        for field, value in fields.items():
                            setattr(row, field, value)
                        row.revision += 1
                    user.input_revision += 1
                    if plan is not None:
                        await database.flush()
                        after = await current_plan_tasks(database, plan, progress, scope, now)
                        impact = availability_plan_impact(before, after)

                refresh_idle_expiration(current_session, now)
                return AvailabilityMutationResponse(
                    availability=_availability_from_row(row),
                    input_revision=user.input_revision,
                    plan_impact=impact,
                )
        except (InterfaceError, OperationalError):
            raise ContractError("SERVICE_UNAVAILABLE", "数据库暂不可用。", True) from None
