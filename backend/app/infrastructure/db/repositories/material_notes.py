from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from json import dumps
from uuid import uuid4

from sqlalchemy import func, select, update
from sqlalchemy.exc import InterfaceError, OperationalError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.application.errors import ContractError
from app.application.ports.material_notes import MaterialNoteQuery
from app.application.schemas.api.generated import (
    Note,
    NoteCreateRequest,
    NoteList,
    NotePatchRequest,
)
from app.domain.validation import canonical_uuid
from app.infrastructure.db.models.course import CourseRow
from app.infrastructure.db.models.idempotency import IdempotencyRow
from app.infrastructure.db.models.material import MaterialRow
from app.infrastructure.db.models.material_note import MaterialNoteRow
from app.infrastructure.db.models.material_result import MaterialPageRow
from app.infrastructure.db.repositories.account_sessions import (
    check_csrf,
    lock_account_for_session,
    lock_active_session,
    refresh_idle_expiration,
)
from app.infrastructure.db.repositories.assessments import _fingerprint, _save_replay
from app.infrastructure.db.repositories.materials import _owned_material


def _view(row: MaterialNoteRow) -> Note:
    return Note.model_validate(
        {
            column.name: getattr(row, column.name)
            for column in row.__table__.columns
            if getattr(row, column.name) is not None
        }
    )


def _regions(payload: NoteCreateRequest | NotePatchRequest, page_count: int):
    if not isinstance(payload.regions, list):
        return None
    if any(
        r.page > page_count or r.x + r.width > 1.0000001 or r.y + r.height > 1.0000001
        for r in payload.regions
    ):
        raise ContractError("INVALID_SOURCE", "标注超出资料页码或页面边界。")
    return [r.model_dump() for r in payload.regions]


async def _owned_note(database: AsyncSession, user_id: str, note_id: str) -> MaterialNoteRow:
    if canonical_uuid(note_id):
        row = await database.scalar(
            select(MaterialNoteRow)
            .join(MaterialRow, MaterialRow.id == MaterialNoteRow.material_id)
            .join(CourseRow, CourseRow.id == MaterialRow.course_id)
            .where(
                MaterialNoteRow.id == note_id,
                MaterialRow.user_id == user_id,
                MaterialRow.deleted_at.is_(None),
                CourseRow.user_id == user_id,
                CourseRow.deleted_at.is_(None),
            )
        )
        if row is not None:
            return row
    raise ContractError("NOT_FOUND", "笔记不存在。")


def _check_revision(row: MaterialNoteRow, revision: int) -> None:
    if row.revision != revision:
        raise ContractError(
            "VERSION_CONFLICT",
            "笔记已更新，请刷新后重试。",
            details={"expectedRevision": revision, "currentRevision": row.revision},
        )


class PostgresMaterialNotes:
    def __init__(self, sessions: async_sessionmaker) -> None:
        self.sessions = sessions

    @asynccontextmanager
    async def _transaction(
        self, token_hash: bytes, *, write: bool = False, csrf: str | None = None
    ) -> AsyncIterator[tuple[AsyncSession, str, datetime]]:
        try:
            async with self.sessions.begin() as database:
                user = await lock_account_for_session(database, token_hash)
                session, now = await lock_active_session(database, token_hash)
                if write:
                    check_csrf(session, csrf)
                yield database, user.id, now
                refresh_idle_expiration(session, now)
        except (InterfaceError, OperationalError):
            raise ContractError("SERVICE_UNAVAILABLE", "数据库暂不可用。", True) from None

    async def list_notes(
        self, token_hash: bytes, material_id: str, query: MaterialNoteQuery
    ) -> NoteList:
        async with self._transaction(token_hash) as (database, user_id, _):
            material = await _owned_material(database, user_id, material_id)
            filters = [MaterialNoteRow.material_id == material.id]
            if query.page is not None:
                filters.append(MaterialNoteRow.page == query.page)
            total = await database.scalar(
                select(func.count()).select_from(MaterialNoteRow).where(*filters)
            )
            if query.offset >= total:
                return NoteList(items=[], total=total)
            rows = await database.scalars(
                select(MaterialNoteRow)
                .where(*filters)
                .order_by(MaterialNoteRow.created_at.desc(), MaterialNoteRow.id)
                .offset(query.offset)
                .limit(query.limit)
            )
            return NoteList(items=[_view(row) for row in rows], total=total)

    async def create_note(
        self, token_hash: bytes, csrf: str | None, material_id: str, payload: NoteCreateRequest
    ) -> Note:
        key = payload.idempotency_key
        fingerprint = _fingerprint(payload.model_dump(mode="json", exclude={"idempotency_key"}))
        async with self._transaction(token_hash, write=True, csrf=csrf) as (database, user_id, now):
            material = await _owned_material(database, user_id, material_id)
            path = f"/api/materials/{material.id}/notes"
            previous = await database.get(IdempotencyRow, (user_id, "POST", path, key))
            if previous is not None:
                if previous.request_hash != fingerprint:
                    raise ContractError("IDEMPOTENCY_CONFLICT", "该幂等键已用于其他请求。")
                if previous.status_code == 404:
                    raise ContractError("NOT_FOUND", "笔记不存在。")
                return Note.model_validate_json(dumps(previous.response_body))

            page = None
            if material.status == "ready" and payload.page <= material.page_count:
                page = await database.get(MaterialPageRow, (material.id, payload.page))
            if (
                material.status != "ready"
                or payload.page > material.page_count
                or (
                    payload.quote
                    and (
                        not payload.quote.strip() or page is None or payload.quote not in page.text
                    )
                )
            ):
                raise ContractError("INVALID_SOURCE", "引用须来自该资料的可读页面。")

            row = MaterialNoteRow(
                id=str(uuid4()),
                material_id=material.id,
                page=payload.page,
                regions=_regions(payload, material.page_count),
                quote=payload.quote,
                text=payload.text,
                revision=1,
                created_at=now.astimezone(UTC).replace(microsecond=0),
            )
            database.add(row)
            note = _view(row)
            return await _save_replay(database, user_id, "POST", path, key, fingerprint, note, 201)

    async def update_note(
        self, token_hash: bytes, csrf: str | None, note_id: str, payload: NotePatchRequest
    ) -> Note:
        async with self._transaction(token_hash, write=True, csrf=csrf) as (database, user_id, _):
            row = await _owned_note(database, user_id, note_id)
            _check_revision(row, payload.revision)
            material = await database.get(MaterialRow, row.material_id)
            regions = _regions(payload, material.page_count)
            text = payload.text if isinstance(payload.text, str) else row.text
            if text != row.text or (regions is not None and regions != (row.regions or [])):
                row.text = text
                if regions is not None:
                    row.regions = regions
                row.revision += 1
            return _view(row)

    async def delete_note(
        self, token_hash: bytes, csrf: str | None, note_id: str, revision: int
    ) -> None:
        async with self._transaction(token_hash, write=True, csrf=csrf) as (database, user_id, _):
            row = await _owned_note(database, user_id, note_id)
            _check_revision(row, revision)
            await database.execute(
                update(IdempotencyRow)
                .where(
                    IdempotencyRow.user_id == user_id,
                    IdempotencyRow.method == "POST",
                    IdempotencyRow.path == f"/api/materials/{row.material_id}/notes",
                    IdempotencyRow.response_body["id"].astext == row.id,
                )
                # Keep the request fingerprint so a late retry cannot recreate a deleted note.
                .values(status_code=404, response_body={})
            )
            await database.delete(row)
