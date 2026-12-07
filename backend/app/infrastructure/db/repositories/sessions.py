from datetime import datetime, timedelta
from hashlib import blake2b
from math import ceil

from sqlalchemy import delete, func, select
from sqlalchemy.exc import InterfaceError, OperationalError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.application.errors import ContractError
from app.application.ports.sessions import (
    SESSION_ABSOLUTE_SECONDS,
    SESSION_IDLE_SECONDS,
    NewSession,
)
from app.infrastructure.db.models.session import LoginFailureRow, SessionRow
from app.infrastructure.db.models.user import UserRow

_LOGIN_FAILURE_LIMIT = 10
_LOGIN_WINDOW = timedelta(seconds=60)
_EXPIRED_FAILURE_BATCH_SIZE = 100


def _login_lock_key(value: str) -> int:
    digest = blake2b(value.encode("ascii"), digest_size=8, person=b"exampilot-login").digest()
    return int.from_bytes(digest, "big", signed=True)


async def _retry_after(
    session: AsyncSession, username: str, client_ip: str, now: datetime
) -> int | None:
    window_start = now - _LOGIN_WINDOW
    failure_at = LoginFailureRow.failed_at
    limits = [
        select(failure_at)
        .where(key == value, failure_at > window_start)
        .order_by(failure_at.desc())
        .offset(_LOGIN_FAILURE_LIMIT - 1)
        .limit(1)
        .scalar_subquery()
        for key, value in (
            (LoginFailureRow.username, username),
            (LoginFailureRow.client_ip, client_ip),
        )
    ]
    cutoff_times = (await session.execute(select(*limits))).one()
    latest_cutoff = max((cutoff for cutoff in cutoff_times if cutoff is not None), default=None)
    if latest_cutoff is None:
        return None
    return max(1, ceil((latest_cutoff + _LOGIN_WINDOW - now).total_seconds()))


class PostgresSessionRepository:
    def __init__(self, sessions: async_sessionmaker) -> None:
        self.sessions = sessions

    async def retry_after(self, username: str, client_ip: str) -> int | None:
        try:
            async with self.sessions() as session:
                now = (await session.execute(select(func.clock_timestamp()))).scalar_one()
                return await _retry_after(session, username, client_ip, now)
        except (InterfaceError, OperationalError):
            raise ContractError("SERVICE_UNAVAILABLE", "数据库暂不可用。", True) from None

    async def finish_attempt(
        self, username: str, client_ip: str, new_session: NewSession | None
    ) -> int | None:
        try:
            async with self.sessions.begin() as session:
                lock_keys = sorted(
                    (_login_lock_key(f"account:{username}"), _login_lock_key(f"ip:{client_ip}"))
                )
                for lock_key in lock_keys:
                    await session.execute(select(func.pg_advisory_xact_lock(lock_key)))

                now = (await session.execute(select(func.clock_timestamp()))).scalar_one()
                retry_after = await _retry_after(session, username, client_ip, now)
                if retry_after is not None:
                    return retry_after

                if new_session is None:
                    session.add(
                        LoginFailureRow(username=username, client_ip=client_ip, failed_at=now)
                    )
                else:
                    # Share the account row lock with password changes before issuing a session.
                    current_password_hash = await session.scalar(
                        select(UserRow.password_hash)
                        .where(UserRow.id == new_session.user_id)
                        .with_for_update()
                    )
                    if current_password_hash != new_session.verified_password_hash:
                        raise ContractError("INVALID_CREDENTIALS", "用户名或密码错误。")
                    session.add(
                        SessionRow(
                            user_id=new_session.user_id,
                            token_hash=new_session.token_hash,
                            csrf_token=new_session.csrf_token,
                            created_at=now,
                            idle_expires_at=now + timedelta(seconds=SESSION_IDLE_SECONDS),
                            absolute_expires_at=now + timedelta(seconds=SESSION_ABSOLUTE_SECONDS),
                        )
                    )

                expired_ids = (
                    select(LoginFailureRow.id)
                    .where(LoginFailureRow.failed_at <= now - _LOGIN_WINDOW)
                    .order_by(LoginFailureRow.failed_at)
                    .limit(_EXPIRED_FAILURE_BATCH_SIZE)
                    .with_for_update(skip_locked=True)
                )
                await session.execute(
                    delete(LoginFailureRow).where(LoginFailureRow.id.in_(expired_ids))
                )
        except (InterfaceError, OperationalError):
            raise ContractError("SERVICE_UNAVAILABLE", "数据库暂不可用。", True) from None
        return None
