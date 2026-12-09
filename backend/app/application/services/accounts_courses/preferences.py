from app.application.ports.preferences import PreferencesRepository
from app.application.schemas.api.generated import Preferences, PreferencesPutRequest


class PreferencesService:
    def __init__(self, repository: PreferencesRepository) -> None:
        self.repository = repository

    async def get(self, token_hash: bytes) -> Preferences:
        saved = await self.repository.get_preferences(token_hash)
        if saved is not None:
            return saved
        return Preferences(
            revision=0,
            learning_mode="focus",
            auto_sprint_days=3,
            preferred_task_minutes=45,
            theme="light",
            font_size=16,
        )

    async def replace(
        self, token_hash: bytes, csrf_token: str | None, payload: PreferencesPutRequest
    ) -> Preferences:
        return await self.repository.replace_preferences(token_hash, csrf_token, payload)
