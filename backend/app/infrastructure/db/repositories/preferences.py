from sqlalchemy.exc import InterfaceError, OperationalError
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.application.errors import ContractError
from app.application.schemas.api.generated import Preferences, PreferencesPutRequest
from app.infrastructure.db.models.preferences import PreferencesRow
from app.infrastructure.db.repositories.account_sessions import (
    check_csrf,
    lock_account_for_session,
    lock_active_session,
    refresh_idle_expiration,
)


class PostgresPreferences:
    def __init__(self, sessions: async_sessionmaker) -> None:
        self.sessions = sessions

    async def get_preferences(self, token_hash: bytes) -> Preferences | None:
        try:
            async with self.sessions.begin() as database:
                session, now = await lock_active_session(database, token_hash)
                row = await database.get(PreferencesRow, session.user_id)
                refresh_idle_expiration(session, now)
                return Preferences.model_validate(row, from_attributes=True) if row else None
        except (InterfaceError, OperationalError):
            raise ContractError("SERVICE_UNAVAILABLE", "数据库暂不可用。", True) from None

    async def replace_preferences(
        self, token_hash: bytes, csrf_token: str | None, payload: PreferencesPutRequest
    ) -> Preferences:
        fields = payload.model_dump(by_alias=False, exclude={"revision"})
        try:
            async with self.sessions.begin() as database:
                user = await lock_account_for_session(database, token_hash)
                session, now = await lock_active_session(database, token_hash)
                check_csrf(session, csrf_token)
                row = await database.get(PreferencesRow, user.id)
                current_revision = row.revision if row is not None else 0
                if payload.revision != current_revision:
                    raise ContractError(
                        "VERSION_CONFLICT",
                        "偏好设置已更新，请刷新后重试。",
                        details={
                            "expectedRevision": payload.revision,
                            "currentRevision": current_revision,
                        },
                    )
                if row is None:
                    row = PreferencesRow(user_id=user.id, revision=1, **fields)
                    database.add(row)
                elif any(getattr(row, name) != value for name, value in fields.items()):
                    for name, value in fields.items():
                        setattr(row, name, value)
                    row.revision += 1

                refresh_idle_expiration(session, now)
                return Preferences.model_validate(row, from_attributes=True)
        except (InterfaceError, OperationalError):
            raise ContractError("SERVICE_UNAVAILABLE", "数据库暂不可用。", True) from None
