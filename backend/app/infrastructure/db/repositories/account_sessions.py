from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.exc import InterfaceError, OperationalError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.application.errors import ContractError
from app.application.ports.sessions import SESSION_IDLE_SECONDS
from app.application.schemas.api.generated import CurrentUserResponse, User
from app.domain.sessions import matches_csrf_token
from app.infrastructure.db.models.session import SessionRow
from app.infrastructure.db.models.user import UserRow


async def _locked_active_session(
    database: AsyncSession, token_hash: bytes
) -> tuple[SessionRow, datetime]:
    current_session = await database.scalar(
        select(SessionRow).where(SessionRow.token_hash == token_hash).with_for_update()
    )
    if current_session is None:
        raise ContractError("UNAUTHENTICATED", "请重新登录。")
    now = (await database.execute(select(func.clock_timestamp()))).scalar_one()
    if now >= min(current_session.idle_expires_at, current_session.absolute_expires_at):
        raise ContractError("UNAUTHENTICATED", "请重新登录。")
    return current_session, now


def _check_csrf(current_session: SessionRow, csrf_token: str | None) -> None:
    if not matches_csrf_token(current_session.csrf_token, csrf_token):
        raise ContractError("CSRF_INVALID", "请求的 CSRF 凭证无效。")


def _refresh_idle_expiration(current_session: SessionRow, now: datetime) -> None:
    current_session.idle_expires_at = min(
        now + timedelta(seconds=SESSION_IDLE_SECONDS), current_session.absolute_expires_at
    )


class PostgresAccountSessionRepository:
    def __init__(self, sessions: async_sessionmaker) -> None:
        self.sessions = sessions

    async def revoke_session(self, token_hash: bytes, csrf_token: str | None) -> None:
        try:
            async with self.sessions.begin() as database:
                current_session, _ = await _locked_active_session(database, token_hash)
                _check_csrf(current_session, csrf_token)
                await database.delete(current_session)
        except (InterfaceError, OperationalError):
            raise ContractError("SERVICE_UNAVAILABLE", "数据库暂不可用。", True) from None

    async def get_current_user(self, token_hash: bytes) -> CurrentUserResponse:
        try:
            async with self.sessions.begin() as database:
                current_session, now = await _locked_active_session(database, token_hash)
                user = await database.get(UserRow, current_session.user_id)
                if user is None:
                    raise ContractError("UNAUTHENTICATED", "请重新登录。")
                _refresh_idle_expiration(current_session, now)
                return CurrentUserResponse(
                    user=User.model_validate(user, from_attributes=True),
                    csrf_token=current_session.csrf_token,
                )
        except (InterfaceError, OperationalError):
            raise ContractError("SERVICE_UNAVAILABLE", "数据库暂不可用。", True) from None
