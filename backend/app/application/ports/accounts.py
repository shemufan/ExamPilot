from typing import Protocol

from app.application.schemas.api.generated import User


class PasswordHasher(Protocol):
    async def hash(self, password: str) -> str: ...


class UserRepository(Protocol):
    async def create(self, user: User, password_hash: str) -> bool:
        """Return false if the username already exists."""
        ...
