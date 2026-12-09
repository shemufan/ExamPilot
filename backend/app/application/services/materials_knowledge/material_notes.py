from app.application.errors import ContractError
from app.application.ports.material_notes import MaterialNoteQuery, MaterialNoteRepository
from app.application.schemas.api.generated import (
    Note,
    NoteCreateRequest,
    NoteList,
    NotePatchRequest,
)


class MaterialNoteService:
    def __init__(self, repository: MaterialNoteRepository) -> None:
        self.repository = repository

    async def list(self, token_hash: bytes, material_id: str, query: MaterialNoteQuery) -> NoteList:
        return await self.repository.list_notes(token_hash, material_id, query)

    async def create(
        self, token_hash: bytes, csrf: str | None, material_id: str, payload: NoteCreateRequest
    ) -> Note:
        if any("\x00" in field for field in (payload.quote, payload.text, payload.idempotency_key)):
            raise ContractError("INVALID_INPUT", "笔记字段包含不支持的字符。")
        return await self.repository.create_note(token_hash, csrf, material_id, payload)

    async def update(
        self, token_hash: bytes, csrf: str | None, note_id: str, payload: NotePatchRequest
    ) -> Note:
        if isinstance(payload.text, str) and "\x00" in payload.text:
            raise ContractError("INVALID_INPUT", "笔记正文包含不支持的字符。")
        return await self.repository.update_note(token_hash, csrf, note_id, payload)

    async def delete(
        self, token_hash: bytes, csrf: str | None, note_id: str, revision: int
    ) -> None:
        await self.repository.delete_note(token_hash, csrf, note_id, revision)
