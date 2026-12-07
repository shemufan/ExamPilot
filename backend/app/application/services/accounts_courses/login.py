from dataclasses import dataclass, field
from secrets import token_urlsafe

from app.application.errors import ContractError
from app.application.ports.accounts import AccountLookup, PasswordVerifier
from app.application.ports.sessions import (
    SESSION_ABSOLUTE_SECONDS,
    SESSION_IDLE_SECONDS,
    NewSession,
    SessionRepository,
)
from app.application.schemas.api.generated import LoginRequest, LoginResponse
from app.domain.sessions import hash_session_token


@dataclass(frozen=True)
class LoginResult:
    response: LoginResponse = field(repr=False)
    session_token: str = field(repr=False)


class LoginService:
    def __init__(
        self, users: AccountLookup, passwords: PasswordVerifier, sessions: SessionRepository
    ) -> None:
        self.users = users
        self.passwords = passwords
        self.sessions = sessions

    async def login(self, payload: LoginRequest, client_ip: str) -> LoginResult:
        username = payload.username.lower()
        self._check_limit(await self.sessions.retry_after(username, client_ip))

        account = await self.users.find_by_username(username)
        password_hash = account.password_hash if account is not None else None
        verified = await self.passwords.verify(payload.password, password_hash)
        if account is None or not verified:
            self._check_limit(await self.sessions.finish_attempt(username, client_ip, None))
            raise ContractError("INVALID_CREDENTIALS", "用户名或密码错误。")

        session_token = token_urlsafe(32)
        csrf_token = token_urlsafe(32)
        session = NewSession(
            user_id=account.user.id,
            token_hash=hash_session_token(session_token),
            csrf_token=csrf_token,
            verified_password_hash=account.password_hash,
        )
        self._check_limit(await self.sessions.finish_attempt(username, client_ip, session))
        return LoginResult(
            response=LoginResponse(
                user=account.user,
                csrf_token=csrf_token,
                idle_timeout_seconds=SESSION_IDLE_SECONDS,
                absolute_timeout_seconds=SESSION_ABSOLUTE_SECONDS,
            ),
            session_token=session_token,
        )

    @staticmethod
    def _check_limit(retry_after: int | None) -> None:
        if retry_after is not None:
            raise ContractError(
                "RATE_LIMITED",
                "登录失败次数过多，请稍后重试。",
                retryable=True,
                details={"retryAfterSeconds": retry_after},
            )
