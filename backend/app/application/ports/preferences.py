from typing import Protocol

from app.application.schemas.api.generated import Preferences, PreferencesPutRequest


class PreferencesRepository(Protocol):
    async def get_preferences(self, token_hash: bytes) -> Preferences | None: ...

    async def replace_preferences(
        self, token_hash: bytes, csrf_token: str | None, payload: PreferencesPutRequest
    ) -> Preferences: ...
