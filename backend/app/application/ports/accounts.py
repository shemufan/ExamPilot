from dataclasses import dataclass, field
from typing import Protocol

from app.application.schemas.api.generated import User


class PasswordHasher(Protocol):
    async def hash(self, password: str) -> str: ...


class UserRepository(Protocol):
    async def create(self, user: User, password_hash: str) -> bool:
        """Return false if the username already exists."""
        ...


@dataclass(frozen=True)
class AccountCredentials:
    user: User
    password_hash: str = field(repr=False)


class AccountLookup(Protocol):
    async def find_by_username(self, username: str) -> AccountCredentials | None: ...


class PasswordVerifier(Protocol):
    async def verify(self, password: str, password_hash: str | None) -> bool: ...
