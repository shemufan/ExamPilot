from dataclasses import dataclass
from typing import Protocol

from app.application.schemas.api.generated import (
    Note,
    NoteCreateRequest,
    NoteList,
    NotePatchRequest,
)


@dataclass(frozen=True)
class MaterialNoteQuery:
    page: int | None
    limit: int
    offset: int


class MaterialNoteRepository(Protocol):
    async def list_notes(
        self, token_hash: bytes, material_id: str, query: MaterialNoteQuery
    ) -> NoteList: ...

    async def create_note(
        self, token_hash: bytes, csrf: str | None, material_id: str, payload: NoteCreateRequest
    ) -> Note: ...

    async def update_note(
        self, token_hash: bytes, csrf: str | None, note_id: str, payload: NotePatchRequest
    ) -> Note: ...

    async def delete_note(
        self, token_hash: bytes, csrf: str | None, note_id: str, revision: int
    ) -> None: ...
