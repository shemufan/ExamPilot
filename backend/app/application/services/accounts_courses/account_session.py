from app.application.ports.sessions import AccountSessionRepository
from app.application.schemas.api.generated import CurrentUserResponse


class AccountSessionService:
    def __init__(self, sessions: AccountSessionRepository) -> None:
        self.sessions = sessions

    async def logout(self, token_hash: bytes, csrf_token: str | None) -> None:
        await self.sessions.revoke_session(token_hash, csrf_token)

    async def get_current_user(self, token_hash: bytes) -> CurrentUserResponse:
        return await self.sessions.get_current_user(token_hash)
