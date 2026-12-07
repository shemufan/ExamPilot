from dataclasses import dataclass, field
from typing import Final, Protocol

SESSION_IDLE_SECONDS: Final = 1800
SESSION_ABSOLUTE_SECONDS: Final = 86400


@dataclass(frozen=True)
class NewSession:
    user_id: str
    token_hash: bytes = field(repr=False)
    csrf_token: str = field(repr=False)


class SessionRepository(Protocol):
    async def retry_after(self, username: str, client_ip: str) -> int | None: ...

    async def finish_attempt(
        self, username: str, client_ip: str, session: NewSession | None
    ) -> int | None:
        """Recheck the limit and record a failed attempt or a new session atomically."""
        ...
