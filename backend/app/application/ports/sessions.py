from dataclasses import dataclass, field
from typing import Final, Protocol

from app.application.ports.accounts import PasswordHasher, PasswordVerifier
from app.application.schemas.api.generated import CurrentUserResponse, User

SESSION_IDLE_SECONDS: Final = 1800
SESSION_ABSOLUTE_SECONDS: Final = 86400


@dataclass(frozen=True)
class NewSession:
    user_id: str
    token_hash: bytes = field(repr=False)
    csrf_token: str = field(repr=False)
    verified_password_hash: str = field(repr=False)


class AccountPasswords(PasswordHasher, PasswordVerifier, Protocol):
    """Hash new account passwords and verify existing credentials."""


class SessionRepository(Protocol):
    async def retry_after(self, username: str, client_ip: str) -> int | None: ...

    async def finish_attempt(
        self, username: str, client_ip: str, session: NewSession | None
    ) -> int | None:
        """Recheck the limit and record a failed attempt or a new session atomically."""
        ...


class AccountSessionRepository(Protocol):
    async def revoke_session(self, token_hash: bytes, csrf_token: str | None) -> None: ...

    async def get_current_user(self, token_hash: bytes) -> CurrentUserResponse: ...

    async def update_nickname(
        self,
        token_hash: bytes,
        csrf_token: str | None,
        expected_revision: int,
        nickname: str | None,
    ) -> User: ...

    async def get_password_hash(self, token_hash: bytes, csrf_token: str | None) -> str: ...

    async def change_password(
        self,
        token_hash: bytes,
        csrf_token: str | None,
        verified_password_hash: str,
        new_password_hash: str,
    ) -> None: ...
