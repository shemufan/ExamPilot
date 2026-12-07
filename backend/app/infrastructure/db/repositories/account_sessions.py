from datetime import datetime, timedelta

from sqlalchemy import delete, func, select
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


async def _lock_account_for_session(database: AsyncSession, token_hash: bytes) -> UserRow:
    session_user_id = (
        select(SessionRow.user_id).where(SessionRow.token_hash == token_hash).scalar_subquery()
    )
    user = await database.scalar(
        select(UserRow).where(UserRow.id == session_user_id).with_for_update()
    )
    if user is None:
        raise ContractError("UNAUTHENTICATED", "请重新登录。")
    return user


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

    async def update_nickname(
        self,
        token_hash: bytes,
        csrf_token: str | None,
        expected_revision: int,
        nickname: str | None,
    ) -> User:
        try:
            async with self.sessions.begin() as database:
                user = await _lock_account_for_session(database, token_hash)
                current_session, now = await _locked_active_session(database, token_hash)
                _check_csrf(current_session, csrf_token)
                if user.revision != expected_revision:
                    raise ContractError(
                        "VERSION_CONFLICT",
                        "账号信息已更新，请刷新后重试。",
                        details={
                            "expectedRevision": expected_revision,
                            "currentRevision": user.revision,
                        },
                    )
                if nickname is not None and nickname != user.nickname:
                    user.nickname = nickname
                    user.revision += 1
                _refresh_idle_expiration(current_session, now)
                return User.model_validate(user, from_attributes=True)
        except (InterfaceError, OperationalError):
            raise ContractError("SERVICE_UNAVAILABLE", "数据库暂不可用。", True) from None

    async def get_password_hash(self, token_hash: bytes, csrf_token: str | None) -> str:
        try:
            async with self.sessions() as database:
                current_session, _ = await _locked_active_session(database, token_hash)
                _check_csrf(current_session, csrf_token)
                password_hash = await database.scalar(
                    select(UserRow.password_hash).where(UserRow.id == current_session.user_id)
                )
                if password_hash is None:
                    raise ContractError("UNAUTHENTICATED", "请重新登录。")
                return password_hash
        except (InterfaceError, OperationalError):
            raise ContractError("SERVICE_UNAVAILABLE", "数据库暂不可用。", True) from None

    async def change_password(
        self,
        token_hash: bytes,
        csrf_token: str | None,
        verified_password_hash: str,
        new_password_hash: str,
    ) -> None:
        try:
            async with self.sessions.begin() as database:
                user = await _lock_account_for_session(database, token_hash)
                current_session, _ = await _locked_active_session(database, token_hash)
                _check_csrf(current_session, csrf_token)
                if user.password_hash != verified_password_hash:
                    raise ContractError("INVALID_CREDENTIALS", "当前密码错误。")

                user.password_hash = new_password_hash
                user.revision += 1
                await database.execute(delete(SessionRow).where(SessionRow.user_id == user.id))
        except (InterfaceError, OperationalError):
            raise ContractError("SERVICE_UNAVAILABLE", "数据库暂不可用。", True) from None
