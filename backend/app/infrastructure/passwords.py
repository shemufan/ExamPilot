import asyncio
from secrets import token_urlsafe

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError


class Argon2PasswordHasher:
    def __init__(self) -> None:
        self.hasher = PasswordHasher()
        self.hash_slots = asyncio.Semaphore(2)
        self._dummy_hash = self.hasher.hash(token_urlsafe(32))

    async def hash(self, password: str) -> str:
        async with self.hash_slots:
            return await asyncio.to_thread(self.hasher.hash, password)

    async def verify(self, password: str, password_hash: str | None) -> bool:
        hash_to_verify = self._dummy_hash if password_hash is None else password_hash
        async with self.hash_slots:
            try:
                await asyncio.to_thread(self.hasher.verify, hash_to_verify, password)
            except VerifyMismatchError:
                return False
        return password_hash is not None
