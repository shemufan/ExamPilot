import asyncio

from argon2 import PasswordHasher


class Argon2PasswordHasher:
    def __init__(self) -> None:
        self.hasher = PasswordHasher()
        self.hash_slots = asyncio.Semaphore(2)

    async def hash(self, password: str) -> str:
        async with self.hash_slots:
            return await asyncio.to_thread(self.hasher.hash, password)
