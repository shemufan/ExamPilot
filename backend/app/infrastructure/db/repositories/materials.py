import logging
from collections.abc import Sequence
from dataclasses import replace
from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import and_, case, delete, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import InterfaceError, OperationalError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.application.errors import ContractError
from app.application.ports.materials import (
    MaterialDeleteSnapshot,
    MaterialFile,
    MaterialSearchChunk,
    StagedPdf,
)
from app.application.schemas.api.generated import (
    DeleteResponse,
    JobReceipt,
    KnowledgeCreateRequest,
    KnowledgeMutationResponse,
    KnowledgePatchRequest,
    KnowledgePoint,
    KnowledgePointList,
    Material,
    MaterialList,
    MaterialPage,
    MaterialPagesResponse,
    PlanImpact,
    ReprocessRequest,
    SourceRef,
    UploadReceipt,
)
from app.domain.contract_types import JsonDetails
from app.domain.delete_previews import DeleteImpact, DeletePreviewSigner
from app.domain.knowledge import knowledge_key
from app.domain.validation import canonical_uuid as _canonical_uuid
from app.infrastructure.db.models.course import CourseRow
from app.infrastructure.db.models.idempotency import IdempotencyRow
from app.infrastructure.db.models.job import JobRow
from app.infrastructure.db.models.material import MaterialRow
from app.infrastructure.db.models.material_note import MaterialNoteRow
from app.infrastructure.db.models.material_result import (
    KnowledgeEditRow,
    KnowledgePointRow,
    KnowledgeSourceRow,
    MaterialCheckpointRow,
    MaterialChunkRow,
    MaterialEmbeddingRow,
    MaterialPageRow,
)
from app.infrastructure.db.models.model_consent import ModelConsentRow
from app.infrastructure.db.repositories.account_sessions import (
    check_csrf,
    lock_account_for_session,
    lock_active_session,
    refresh_idle_expiration,
)
from app.infrastructure.db.repositories.plan_impact import (
    planning_input_impact,
    unfinished_course_tasks,
)
from app.infrastructure.storage.material_files import PrivateMaterialFiles

logger = logging.getLogger(__name__)


async def _active_course(database: AsyncSession, user_id: str, course_id: str) -> None:
    if _canonical_uuid(course_id):
        existing = await database.scalar(
            select(CourseRow.id).where(
                CourseRow.id == course_id,
                CourseRow.user_id == user_id,
                CourseRow.deleted_at.is_(None),
            )
        )
        if existing is not None:
            return
    raise ContractError("NOT_FOUND", "课程不存在。")


def published_chunk_query(user_id: str, course_id: str):
    return (
        select(
            MaterialChunkRow.id,
            MaterialChunkRow.material_id,
            MaterialRow.file_name,
            MaterialChunkRow.page,
            MaterialChunkRow.text,
        )
        .select_from(MaterialChunkRow)
        .join(MaterialRow, MaterialRow.id == MaterialChunkRow.material_id)
        .join(CourseRow, CourseRow.id == MaterialRow.course_id)
        .where(
            CourseRow.id == course_id,
            CourseRow.user_id == user_id,
            CourseRow.deleted_at.is_(None),
            MaterialRow.user_id == user_id,
            MaterialRow.deleted_at.is_(None),
            MaterialRow.status == "ready",
            MaterialChunkRow.valid.is_(True),
            MaterialChunkRow.text.is_not(None),
            MaterialChunkRow.text != "",
        )
    )


async def require_material_consent(
    database: AsyncSession, user_id: str, course_id: str, consent_id: str, now: datetime
) -> None:
    consent = (
        await database.get(ModelConsentRow, consent_id) if _canonical_uuid(consent_id) else None
    )
    details = {"purpose": "material_processing", "courseIds": [course_id]}
    if (
        consent is None
        or consent.user_id != user_id
        or consent.purpose != "material_processing"
        or consent.course_ids != [course_id]
        or set(consent.data_categories) != {"course_text", "source_metadata"}
        or consent.expires_at <= now
    ):
        raise ContractError("MODEL_CONSENT_REQUIRED", "请先授权处理该课程资料。", details=details)
    if consent.revoked_at is not None:
        raise ContractError("MODEL_CONSENT_REVOKED", "本次模型授权已撤销。", details=details)


def new_material_job(material_id: str, revision: int, consent_id: str, now: datetime) -> JobRow:
    return JobRow(
        id=str(uuid4()),
        material_id=material_id,
        material_revision=revision,
        consent_id=consent_id,
        status="pending",
        attempt=0,
        generation=1,
        created_at=now,
        available_at=now,
    )


async def _owned_material(
    database: AsyncSession, user_id: str, material_id: str, *, include_deleted: bool = False
) -> MaterialRow:
    if _canonical_uuid(material_id):
        query = (
            select(MaterialRow)
            .join(CourseRow, CourseRow.id == MaterialRow.course_id)
            .where(
                MaterialRow.id == material_id,
                MaterialRow.user_id == user_id,
                CourseRow.user_id == user_id,
            )
        )
        if not include_deleted:
            query = query.where(MaterialRow.deleted_at.is_(None), CourseRow.deleted_at.is_(None))
        row = await database.scalar(query)
        if row is not None:
            return row
    raise ContractError("NOT_FOUND", "资料不存在。")


async def material_delete_impact(database: AsyncSession, ids: Sequence[str]) -> DeleteImpact:
    if not ids:
        return DeleteImpact()
    points = await database.scalars(
        select(KnowledgeSourceRow.knowledge_point_id)
        .distinct()
        .join(MaterialChunkRow, MaterialChunkRow.id == KnowledgeSourceRow.chunk_id)
        .where(
            MaterialChunkRow.material_id.in_(ids),
            MaterialChunkRow.valid.is_(True),
            KnowledgeSourceRow.current.is_(True),
        )
    )
    note_ids = await database.scalars(
        select(MaterialNoteRow.id).where(MaterialNoteRow.material_id.in_(ids))
    )
    return DeleteImpact(
        material_ids=tuple(sorted(ids)),
        knowledge_point_ids=tuple(sorted(points)),
        note_ids=tuple(sorted(note_ids)),
    )


async def _material_delete_snapshot(
    database: AsyncSession, material: MaterialRow, now: datetime
) -> MaterialDeleteSnapshot:
    impact = await material_delete_impact(database, [material.id])
    if impact.knowledge_point_ids:
        # Only delete generated points that will lose their last live source.
        remaining = (
            select(KnowledgeSourceRow.knowledge_point_id)
            .join(MaterialChunkRow, MaterialChunkRow.id == KnowledgeSourceRow.chunk_id)
            .join(MaterialRow, MaterialRow.id == MaterialChunkRow.material_id)
            .where(
                KnowledgeSourceRow.current.is_(True),
                MaterialChunkRow.valid.is_(True),
                MaterialRow.id != material.id,
                MaterialRow.course_id == material.course_id,
                MaterialRow.status == "ready",
                MaterialRow.deleted_at.is_(None),
            )
        )
        points = (
            await database.execute(
                select(
                    KnowledgePointRow.id,
                    KnowledgePointRow.revision,
                    and_(
                        KnowledgePointRow.origin == "generated",
                        KnowledgePointRow.id.not_in(remaining),
                    ),
                ).where(
                    KnowledgePointRow.course_id == material.course_id,
                    KnowledgePointRow.id.in_(impact.knowledge_point_ids),
                )
            )
        ).all()
        impact = replace(
            impact,
            removed_point_ids=tuple(sorted(pid for pid, _, remove in points if remove)),
            point_revisions=tuple(sorted(f"{pid}:{rev}" for pid, rev, _ in points)),
        )
    tasks = await unfinished_course_tasks(database, material.user_id, material.course_id)
    if tasks and material.status == "ready":
        source_ids = set(
            await database.scalars(
                select(MaterialChunkRow.id).where(
                    MaterialChunkRow.material_id == material.id,
                    MaterialChunkRow.valid.is_(True),
                )
            )
        )
        point_ids = set(impact.knowledge_point_ids)
        keys = sorted(
            task.task_key
            for task in tasks
            if point_ids.intersection(task.knowledge_point_ids)
            or any(ref.chunk_id in source_ids for ref in task.source_refs)
        )
        impact = replace(impact, affected_task_keys=tuple(keys))
    return MaterialDeleteSnapshot(material.user_id, material.id, material.revision, now, impact)


def _knowledge_response(point: KnowledgePointRow, sources: list[SourceRef]) -> KnowledgePoint:
    return KnowledgePoint(
        id=point.id,
        course_id=point.course_id,
        title=point.title,
        chapter=point.chapter,
        description=point.description,
        included=point.included,
        origin=point.origin,
        revision=point.revision,
        sources=sources,
        eligible_for_assessment=any(source.valid for source in sources),
    )


def knowledge_edit_snapshot(point: KnowledgePointRow, sources: Sequence[SourceRef]) -> JsonDetails:
    return {
        "title": point.title,
        "chapter": point.chapter,
        "description": point.description,
        "included": point.included,
        "source_chunk_ids": sorted({source.chunk_id for source in sources}),
    }


async def _unique_knowledge_key(
    database: AsyncSession, course_id: str, key: str, point_id: str | None = None
) -> None:
    current = await database.scalar(
        select(KnowledgePointRow.id).where(
            KnowledgePointRow.course_id == course_id,
            KnowledgePointRow.normalized_key == key,
        )
    )
    if current is not None and current != point_id:
        raise ContractError("INVALID_STATE", "该课程的同一章节已有同名知识点，请编辑已有知识点。")


async def _knowledge_sources(
    database: AsyncSession,
    user_id: str,
    course_id: str,
    *,
    point_id: str | None = None,
    chunk_ids: Sequence[str] = (),
) -> list[SourceRef]:
    valid = and_(
        MaterialChunkRow.valid.is_(True),
        MaterialRow.status == "ready",
        MaterialRow.deleted_at.is_(None),
    )
    query = (
        select(
            MaterialChunkRow.id,
            MaterialChunkRow.material_id,
            MaterialRow.file_name,
            MaterialChunkRow.page,
            valid,
        )
        .select_from(MaterialChunkRow)
        .join(MaterialRow, MaterialRow.id == MaterialChunkRow.material_id)
        .where(MaterialRow.course_id == course_id, MaterialRow.user_id == user_id)
        .order_by(MaterialChunkRow.material_id, MaterialChunkRow.page, MaterialChunkRow.id)
    )
    if point_id is not None:
        query = query.join(KnowledgeSourceRow, KnowledgeSourceRow.chunk_id == MaterialChunkRow.id)
        query = query.where(
            KnowledgeSourceRow.knowledge_point_id == point_id, KnowledgeSourceRow.current.is_(True)
        )
    else:
        if not chunk_ids:
            return []
        if not all(_canonical_uuid(chunk_id) for chunk_id in chunk_ids):
            raise ContractError("INVALID_SOURCE", "只能引用本课程已发布的有效片段。")
        query = query.where(MaterialChunkRow.id.in_(chunk_ids), valid)
    rows = (await database.execute(query)).all()
    if point_id is None and len(rows) != len(chunk_ids):
        raise ContractError("INVALID_SOURCE", "只能引用本课程已发布的有效片段。")
    return [
        SourceRef(
            chunk_id=chunk, material_id=material, file_name=file_name, page=page, valid=is_valid
        )
        for chunk, material, file_name, page, is_valid in rows
    ]


async def _add_knowledge_sources(
    database: AsyncSession, point_id: str, chunk_ids: set[str]
) -> None:
    if chunk_ids:
        await database.execute(
            insert(KnowledgeSourceRow)
            .values(
                [
                    {"knowledge_point_id": point_id, "chunk_id": chunk_id}
                    for chunk_id in sorted(chunk_ids)
                ]
            )
            .on_conflict_do_update(
                index_elements=["knowledge_point_id", "chunk_id"], set_={"current": True}
            )
        )


async def invalidate_materials(database: AsyncSession, ids: Sequence[str], now: datetime) -> None:
    if not ids:
        return
    await database.execute(
        update(JobRow)
        .where(JobRow.material_id.in_(ids), JobRow.status.in_(("pending", "running")))
        .values(
            cancel_requested=True,
            status=case((JobRow.status == "pending", "cancelled"), else_=JobRow.status),
        )
    )
    await database.execute(
        update(MaterialRow)
        .where(MaterialRow.id.in_(ids))
        .values(
            status="deleted",
            deleted_at=now,
            revision=MaterialRow.revision + 1,
        )
    )
    await database.execute(delete(MaterialPageRow).where(MaterialPageRow.material_id.in_(ids)))
    await database.execute(delete(MaterialNoteRow).where(MaterialNoteRow.material_id.in_(ids)))
    await database.execute(
        delete(IdempotencyRow).where(
            IdempotencyRow.method == "POST",
            IdempotencyRow.path.in_([f"/api/materials/{material_id}/notes" for material_id in ids]),
        )
    )
    await database.execute(
        update(MaterialChunkRow)
        .where(MaterialChunkRow.material_id.in_(ids))
        .values(
            valid=False,
            text=None,
            embedding=None,
        )
    )
    job_ids = select(JobRow.id).where(JobRow.material_id.in_(ids))
    await database.execute(
        delete(MaterialCheckpointRow).where(MaterialCheckpointRow.job_id.in_(job_ids))
    )
    await database.execute(
        delete(MaterialEmbeddingRow).where(MaterialEmbeddingRow.job_id.in_(job_ids))
    )


async def _point_for_write(
    database: AsyncSession, user_id: str, point_id: str, revision: int
) -> KnowledgePointRow:
    point = None
    if _canonical_uuid(point_id):
        point = await database.scalar(
            select(KnowledgePointRow)
            .join(CourseRow, CourseRow.id == KnowledgePointRow.course_id)
            .where(
                KnowledgePointRow.id == point_id,
                CourseRow.user_id == user_id,
                CourseRow.deleted_at.is_(None),
            )
        )
    if point is None:
        raise ContractError("NOT_FOUND", "知识点不存在。")
    if point.revision != revision:
        raise ContractError(
            "VERSION_CONFLICT",
            "知识点已更新，请刷新后重试。",
            details={
                "expectedRevision": revision,
                "currentRevision": point.revision,
            },
        )
    return point


class PostgresMaterials:
    def __init__(
        self,
        sessions: async_sessionmaker,
        files: PrivateMaterialFiles,
        signer: DeletePreviewSigner | None,
    ) -> None:
        self.sessions = sessions
        self.files = files
        self.signer = signer

    async def list_materials(self, token_hash: bytes, course_id: str) -> MaterialList:
        try:
            async with self.sessions.begin() as database:
                session, now = await lock_active_session(database, token_hash)
                await _active_course(database, session.user_id, course_id)
                rows = await database.execute(
                    select(MaterialRow, JobRow.id)
                    .join(
                        JobRow,
                        and_(
                            JobRow.material_id == MaterialRow.id,
                            JobRow.material_revision == MaterialRow.revision,
                        ),
                    )
                    .where(
                        MaterialRow.user_id == session.user_id,
                        MaterialRow.course_id == course_id,
                        MaterialRow.deleted_at.is_(None),
                    )
                    .order_by(MaterialRow.created_at.desc(), MaterialRow.id)
                )
                items = [
                    Material(
                        id=row.id,
                        course_id=row.course_id,
                        file_name=row.file_name,
                        size_bytes=row.size_bytes,
                        page_count=row.page_count,
                        status=row.status,
                        unparsed_pages=row.unparsed_pages,
                        revision=row.revision,
                        job_id=job_id,
                        created_at=row.created_at.astimezone(UTC),
                    )
                    for row, job_id in rows
                ]
                refresh_idle_expiration(session, now)
                return MaterialList(items=items, total=len(items))
        except (InterfaceError, OperationalError):
            raise ContractError("SERVICE_UNAVAILABLE", "数据库暂不可用。", True) from None

    async def list_knowledge_points(
        self, token_hash: bytes, course_id: str, included: bool | None
    ) -> KnowledgePointList:
        try:
            async with self.sessions.begin() as database:
                session, now = await lock_active_session(database, token_hash)
                if not _canonical_uuid(course_id):
                    raise ContractError("NOT_FOUND", "课程不存在。")

                points_filter = KnowledgePointRow.course_id == CourseRow.id
                if included is not None:
                    points_filter = and_(points_filter, KnowledgePointRow.included.is_(included))

                sources = (
                    select(
                        KnowledgeSourceRow.knowledge_point_id,
                        MaterialChunkRow.id.label("chunk_id"),
                        MaterialChunkRow.material_id,
                        MaterialChunkRow.page,
                        MaterialRow.file_name,
                        and_(
                            MaterialChunkRow.valid.is_(True),
                            MaterialRow.status == "ready",
                            MaterialRow.deleted_at.is_(None),
                        ).label("valid"),
                    )
                    .select_from(KnowledgeSourceRow)
                    .join(MaterialChunkRow, MaterialChunkRow.id == KnowledgeSourceRow.chunk_id)
                    .join(MaterialRow, MaterialRow.id == MaterialChunkRow.material_id)
                    .where(
                        MaterialRow.course_id == course_id,
                        MaterialRow.user_id == session.user_id,
                        KnowledgeSourceRow.current.is_(True),
                    )
                    .subquery()
                )
                rows = (
                    await database.execute(
                        select(KnowledgePointRow, sources)
                        .select_from(CourseRow)
                        .outerjoin(KnowledgePointRow, points_filter)
                        .outerjoin(sources, sources.c.knowledge_point_id == KnowledgePointRow.id)
                        .where(
                            CourseRow.id == course_id,
                            CourseRow.user_id == session.user_id,
                            CourseRow.deleted_at.is_(None),
                        )
                        .order_by(
                            KnowledgePointRow.chapter,
                            KnowledgePointRow.title,
                            KnowledgePointRow.id,
                            sources.c.material_id,
                            sources.c.page,
                            sources.c.chunk_id,
                        )
                    )
                ).all()
                if not rows:
                    raise ContractError("NOT_FOUND", "课程不存在。")

                points: dict[str, tuple[KnowledgePointRow, list[SourceRef]]] = {}
                for point, _, chunk_id, material_id, page, file_name, valid in rows:
                    if point is None:
                        continue
                    _, point_sources = points.setdefault(point.id, (point, []))
                    if chunk_id is not None:
                        point_sources.append(
                            SourceRef(
                                chunk_id=chunk_id,
                                material_id=material_id,
                                page=page,
                                file_name=file_name,
                                valid=valid,
                            )
                        )
                items = [
                    _knowledge_response(point, point_sources)
                    for point, point_sources in points.values()
                ]
                refresh_idle_expiration(session, now)
                return KnowledgePointList(items=items, total=len(items))
        except (InterfaceError, OperationalError):
            raise ContractError("SERVICE_UNAVAILABLE", "数据库暂不可用。", True) from None

    async def create_knowledge_point(
        self,
        token_hash: bytes,
        csrf: str | None,
        course_id: str,
        request: KnowledgeCreateRequest,
        request_hash: bytes,
    ) -> KnowledgePoint:
        try:
            async with self.sessions.begin() as database:
                user = await lock_account_for_session(database, token_hash)
                session, now = await lock_active_session(database, token_hash)
                check_csrf(session, csrf)
                await _active_course(database, user.id, course_id)
                path = f"/api/courses/{course_id}/knowledge-points"
                previous = await database.get(
                    IdempotencyRow, (user.id, "POST", path, request.idempotency_key)
                )
                refresh_idle_expiration(session, now)
                if previous is not None:
                    if previous.request_hash != request_hash:
                        raise ContractError(
                            "IDEMPOTENCY_CONFLICT", "该幂等键已用于其他知识点请求。"
                        )
                    return KnowledgePoint.model_validate(previous.response_body)

                key = knowledge_key(request.title, request.chapter)
                await _unique_knowledge_key(database, course_id, key)
                sources = await _knowledge_sources(
                    database, user.id, course_id, chunk_ids=request.source_chunk_ids
                )
                point = KnowledgePointRow(
                    id=str(uuid4()),
                    course_id=course_id,
                    normalized_key=key,
                    title=request.title,
                    chapter=request.chapter,
                    description=request.description,
                    included=request.included,
                    origin="manual",
                    revision=1,
                )
                database.add(point)
                await database.flush()
                await _add_knowledge_sources(database, point.id, set(request.source_chunk_ids))
                if point.included:
                    user.input_revision += 1
                result = _knowledge_response(point, sources)
                database.add(
                    IdempotencyRow(
                        user_id=user.id,
                        method="POST",
                        path=path,
                        key=request.idempotency_key,
                        request_hash=request_hash,
                        status_code=201,
                        response_body=result.model_dump(mode="json"),
                    )
                )
                return result
        except (InterfaceError, OperationalError):
            raise ContractError("SERVICE_UNAVAILABLE", "数据库暂不可用。", True) from None

    async def delete_knowledge_point(
        self, token_hash: bytes, csrf: str | None, point_id: str, revision: int
    ) -> None:
        try:
            async with self.sessions.begin() as database:
                user = await lock_account_for_session(database, token_hash)
                session, now = await lock_active_session(database, token_hash)
                check_csrf(session, csrf)
                point = await _point_for_write(database, user.id, point_id, revision)
                await database.delete(point)
                user.input_revision += 1
                refresh_idle_expiration(session, now)
        except (InterfaceError, OperationalError):
            raise ContractError("SERVICE_UNAVAILABLE", "数据库暂不可用。", True) from None

    async def update_knowledge_point(
        self, token_hash: bytes, csrf: str | None, point_id: str, request: KnowledgePatchRequest
    ) -> KnowledgeMutationResponse:
        try:
            async with self.sessions.begin() as database:
                user = await lock_account_for_session(database, token_hash)
                session, now = await lock_active_session(database, token_hash)
                check_csrf(session, csrf)
                point = await _point_for_write(database, user.id, point_id, request.revision)
                sources = await _knowledge_sources(
                    database, user.id, point.course_id, point_id=point_id
                )
                old_ids = {source.chunk_id for source in sources}
                before = knowledge_edit_snapshot(point, sources)
                changes = request.model_dump(mode="json", by_alias=False, exclude={"revision"})
                if "source_chunk_ids" in changes:
                    sources = await _knowledge_sources(
                        database, user.id, point.course_id, chunk_ids=changes["source_chunk_ids"]
                    )
                    changes["source_chunk_ids"].sort()
                after = before | changes
                review = before != after and (before["included"] or after["included"])
                if before != after:
                    key = knowledge_key(after["title"], after["chapter"])
                    await _unique_knowledge_key(database, point.course_id, key, point.id)
                    point.title = after["title"]
                    point.chapter = after["chapter"]
                    point.description = after["description"]
                    point.included = after["included"]
                    point.normalized_key = key
                    point.revision += 1
                    if review:
                        user.input_revision += 1
                    new_ids = set(after["source_chunk_ids"])
                    removed = old_ids - new_ids
                    if removed:
                        await database.execute(
                            update(KnowledgeSourceRow)
                            .where(
                                KnowledgeSourceRow.knowledge_point_id == point.id,
                                KnowledgeSourceRow.chunk_id.in_(removed),
                            )
                            .values(current=False)
                        )
                    await _add_knowledge_sources(database, point.id, new_ids - old_ids)
                    database.add(
                        KnowledgeEditRow(
                            knowledge_point_id=point.id,
                            revision=point.revision,
                            edited_at=now,
                            before=before,
                            after=after,
                        )
                    )

                refresh_idle_expiration(session, now)
                return KnowledgeMutationResponse(
                    knowledge_point=_knowledge_response(point, sources),
                    input_revision=user.input_revision,
                    plan_impact=PlanImpact(
                        review_suggested=review,
                        affected_task_keys=[],
                        reasons=["PLANNING_INPUT_CHANGED"] if review else [],
                    ),
                )
        except (InterfaceError, OperationalError):
            raise ContractError("SERVICE_UNAVAILABLE", "数据库暂不可用。", True) from None

    async def get_file(self, token_hash: bytes, material_id: str) -> MaterialFile:
        try:
            async with self.sessions.begin() as database:
                session, now = await lock_active_session(database, token_hash)
                material = await _owned_material(
                    database, session.user_id, material_id, include_deleted=True
                )
                if material.deleted_at is not None:
                    raise ContractError("INVALID_STATE", "资料已删除。")
                await _active_course(database, session.user_id, material.course_id)
                refresh_idle_expiration(session, now)
                return MaterialFile(material.id, material.file_name, material.size_bytes)
        except (InterfaceError, OperationalError):
            raise ContractError("SERVICE_UNAVAILABLE", "数据库暂不可用。", True) from None

    async def get_pages(
        self, token_hash: bytes, material_id: str, first: int, last: int
    ) -> MaterialPagesResponse:
        try:
            async with self.sessions.begin() as database:
                user = await lock_account_for_session(database, token_hash)
                session, now = await lock_active_session(database, token_hash)
                material = await _owned_material(database, user.id, material_id)
                if material.status != "ready":
                    raise ContractError("INVALID_STATE", "资料正文尚未发布。")
                if last > material.page_count:
                    raise ContractError("INVALID_INPUT", "请求范围超过资料的总页数。")
                rows = await database.execute(
                    select(MaterialPageRow.page, MaterialPageRow.text).where(
                        MaterialPageRow.material_id == material.id,
                        MaterialPageRow.page.between(first, last),
                    )
                )
                texts = dict(rows.tuples().all())
                refresh_idle_expiration(session, now)
                return MaterialPagesResponse(
                    material_id=material.id,
                    total_pages=material.page_count,
                    pages=[
                        MaterialPage(
                            page=page,
                            text=texts[page][:2000] if page in texts else None,
                            parsed=page in texts,
                        )
                        for page in range(first, last + 1)
                    ],
                )
        except (InterfaceError, OperationalError):
            raise ContractError("SERVICE_UNAVAILABLE", "数据库暂不可用。", True) from None

    async def get_source(self, token_hash: bytes, chunk_id: str) -> SourceRef:
        try:
            async with self.sessions.begin() as database:
                session, now = await lock_active_session(database, token_hash)
                if not _canonical_uuid(chunk_id):
                    raise ContractError("NOT_FOUND", "来源不存在。")

                result = await database.execute(
                    select(
                        MaterialChunkRow.material_id,
                        MaterialRow.file_name,
                        MaterialChunkRow.page,
                        MaterialChunkRow.valid,
                    )
                    .select_from(MaterialChunkRow)
                    .join(MaterialRow, MaterialRow.id == MaterialChunkRow.material_id)
                    .join(CourseRow, CourseRow.id == MaterialRow.course_id)
                    .where(
                        MaterialChunkRow.id == chunk_id,
                        MaterialRow.user_id == session.user_id,
                        CourseRow.user_id == session.user_id,
                    )
                )
                source = result.one_or_none()
                if source is None:
                    raise ContractError("NOT_FOUND", "来源不存在。")

                refresh_idle_expiration(session, now)
                return SourceRef(
                    chunk_id=chunk_id,
                    material_id=source.material_id,
                    file_name=source.file_name,
                    page=source.page,
                    valid=source.valid,
                )
        except (InterfaceError, OperationalError):
            raise ContractError("SERVICE_UNAVAILABLE", "数据库暂不可用。", True) from None

    async def has_searchable_chunks(
        self, token_hash: bytes, csrf_token: str | None, course_id: str
    ) -> bool:
        try:
            async with self.sessions.begin() as database:
                session, now = await lock_active_session(database, token_hash)
                check_csrf(session, csrf_token)
                await _active_course(database, session.user_id, course_id)
                query = published_chunk_query(session.user_id, course_id)
                has_chunks = await database.scalar(select(query.exists()))
                refresh_idle_expiration(session, now)
                return bool(has_chunks)
        except (InterfaceError, OperationalError):
            raise ContractError("SERVICE_UNAVAILABLE", "数据库暂不可用。", True) from None

    async def search_chunks(
        self, token_hash: bytes, csrf_token: str | None, course_id: str, vector: list[float]
    ) -> list[MaterialSearchChunk]:
        try:
            async with self.sessions.begin() as database:
                session, now = await lock_active_session(database, token_hash)
                check_csrf(session, csrf_token)
                await _active_course(database, session.user_id, course_id)
                cosine_score = (1 - MaterialChunkRow.embedding.cosine_distance(vector)).label(
                    "cosine_score"
                )
                rows = await database.execute(
                    published_chunk_query(session.user_id, course_id).add_columns(cosine_score)
                )
                refresh_idle_expiration(session, now)
                return [
                    MaterialSearchChunk(
                        source=SourceRef(
                            chunk_id=row.id,
                            material_id=row.material_id,
                            file_name=row.file_name,
                            page=row.page,
                            valid=True,
                        ),
                        text=row.text,
                        cosine_score=row.cosine_score,
                    )
                    for row in rows
                ]
        except (InterfaceError, OperationalError):
            raise ContractError("SERVICE_UNAVAILABLE", "数据库暂不可用。", True) from None

    async def authorize_upload(
        self, token_hash: bytes, csrf_token: str | None, course_id: str
    ) -> None:
        try:
            async with self.sessions.begin() as database:
                session, _ = await lock_active_session(database, token_hash)
                check_csrf(session, csrf_token)
                await _active_course(database, session.user_id, course_id)
        except (InterfaceError, OperationalError):
            raise ContractError("SERVICE_UNAVAILABLE", "数据库暂不可用。", True) from None

    async def register_upload(
        self,
        token_hash: bytes,
        csrf_token: str | None,
        course_id: str,
        consent_id: str,
        idempotency_key: str,
        request_hash: bytes,
        files: Sequence[StagedPdf],
    ) -> UploadReceipt:
        promoted: list[str] = []
        committing = False
        try:
            async with self.sessions.begin() as database:
                user = await lock_account_for_session(database, token_hash)
                session, now = await lock_active_session(database, token_hash)
                check_csrf(session, csrf_token)
                await _active_course(database, user.id, course_id)
                path = f"/api/courses/{course_id}/materials"
                previous = await database.get(
                    IdempotencyRow, (user.id, "POST", path, idempotency_key)
                )
                refresh_idle_expiration(session, now)
                if previous is not None:
                    if previous.request_hash != request_hash:
                        raise ContractError("IDEMPOTENCY_CONFLICT", "该幂等键已用于不同的上传。")
                    return UploadReceipt.model_validate(previous.response_body)

                await require_material_consent(database, user.id, course_id, consent_id, now)
                await self._check_upload_limits(database, user.id, course_id, files)
                timestamp = now.astimezone(UTC).replace(microsecond=0)
                database.add_all(
                    [
                        MaterialRow(
                            id=file.id,
                            user_id=user.id,
                            course_id=course_id,
                            file_name=file.file_name,
                            sha256=file.sha256,
                            size_bytes=file.size_bytes,
                            page_count=file.page_count,
                            revision=1,
                            status="pending",
                            unparsed_pages=[],
                            created_at=timestamp,
                        )
                        for file in files
                    ]
                )
                await database.flush()
                jobs = [new_material_job(file.id, 1, consent_id, now) for file in files]
                database.add_all(jobs)
                receipt = UploadReceipt(
                    jobs=[
                        JobReceipt(job_id=job.id, resource_id=job.material_id, status="pending")
                        for job in jobs
                    ]
                )
                database.add(
                    IdempotencyRow(
                        user_id=user.id,
                        method="POST",
                        path=path,
                        key=idempotency_key,
                        request_hash=request_hash,
                        status_code=202,
                        response_body=receipt.model_dump(mode="json"),
                    )
                )
                await database.flush()
                for file in files:
                    promoted.append(file.id)
                    await self.files.promote(file.id)
                committing = True
            return receipt
        except (InterfaceError, OperationalError):
            raise ContractError("SERVICE_UNAVAILABLE", "数据库暂不可用。", True) from None
        finally:
            # A connection loss during COMMIT can hide a successful commit. Keep those files.
            if not committing:
                for material_id in promoted:
                    await self.files.discard_final(material_id)

    async def _check_upload_limits(
        self, database: AsyncSession, user_id: str, course_id: str, files: Sequence[StagedPdf]
    ) -> None:
        hashes = {file.sha256 for file in files}
        duplicate = await database.scalar(
            select(MaterialRow.id)
            .where(
                MaterialRow.course_id == course_id,
                MaterialRow.deleted_at.is_(None),
                MaterialRow.sha256.in_(hashes),
            )
            .limit(1)
        )
        if len(hashes) != len(files) or duplicate is not None:
            raise ContractError("INVALID_STATE", "该课程已存在相同的 PDF，或本批文件重复。")

        count, course_count = (
            await database.execute(
                select(func.count(), func.count().filter(MaterialRow.course_id == course_id)).where(
                    MaterialRow.user_id == user_id, MaterialRow.deleted_at.is_(None)
                )
            )
        ).one()
        for field, current, limit in (
            ("materials", count, 50),
            ("courseMaterials", course_count, 10),
        ):
            if current + len(files) > limit:
                raise ContractError(
                    "LIMIT_EXCEEDED",
                    "上传后资料数量将超过上限。",
                    details={"field": field, "limit": limit, "actual": current + len(files)},
                )

    async def reprocess(
        self,
        token_hash: bytes,
        csrf: str | None,
        material_id: str,
        request: ReprocessRequest,
        request_hash: bytes,
    ) -> JobReceipt:
        try:
            async with self.sessions.begin() as database:
                user = await lock_account_for_session(database, token_hash)
                session, now = await lock_active_session(database, token_hash)
                check_csrf(session, csrf)
                material = await _owned_material(database, user.id, material_id)
                path = f"/api/materials/{material.id}/reprocess"
                previous = await database.get(
                    IdempotencyRow, (user.id, "POST", path, request.idempotency_key)
                )
                refresh_idle_expiration(session, now)
                if previous is not None:
                    if previous.request_hash != request_hash:
                        raise ContractError(
                            "IDEMPOTENCY_CONFLICT", "该幂等键已用于不同的重新处理请求。"
                        )
                    return JobReceipt.model_validate(previous.response_body)
                if request.revision != material.revision:
                    raise ContractError(
                        "VERSION_CONFLICT",
                        "资料已更新，请刷新后重试。",
                        details={
                            "expectedRevision": request.revision,
                            "currentRevision": material.revision,
                        },
                    )
                job = await database.scalar(
                    select(JobRow).where(
                        JobRow.material_id == material.id,
                        JobRow.material_revision == material.revision,
                    )
                )
                if (
                    job is None
                    or job.status not in {"failed", "cancelled"}
                    or material.status not in {"pending", "processing", "failed"}
                    or not await self.files.exists(material.id)
                ):
                    raise ContractError("INVALID_STATE", "当前资料状态无法重新处理。")
                await require_material_consent(
                    database, user.id, material.course_id, request.consent_id, now
                )
                material.status = "pending"
                material.revision += 1
                material.unparsed_pages = []
                new_job = new_material_job(material.id, material.revision, request.consent_id, now)
                receipt = JobReceipt(job_id=new_job.id, resource_id=material.id, status="pending")
                database.add(new_job)
                database.add(
                    IdempotencyRow(
                        user_id=user.id,
                        method="POST",
                        path=path,
                        key=request.idempotency_key,
                        request_hash=request_hash,
                        status_code=202,
                        response_body=receipt.model_dump(mode="json"),
                    )
                )
                return receipt
        except (InterfaceError, OperationalError, OSError):
            raise ContractError("SERVICE_UNAVAILABLE", "资料存储或数据库暂不可用。", True) from None

    async def delete_snapshot(self, token_hash: bytes, material_id: str) -> MaterialDeleteSnapshot:
        try:
            async with self.sessions.begin() as database:
                user = await lock_account_for_session(database, token_hash)
                session, now = await lock_active_session(database, token_hash)
                material = await _owned_material(database, user.id, material_id)
                snapshot = await _material_delete_snapshot(database, material, now)
                refresh_idle_expiration(session, now)
                return snapshot
        except (InterfaceError, OperationalError):
            raise ContractError("SERVICE_UNAVAILABLE", "数据库暂不可用。", True) from None

    async def delete_material(
        self,
        token_hash: bytes,
        csrf: str | None,
        material_id: str,
        delete_token: str,
        idempotency_key: str,
        request_hash: bytes,
    ) -> DeleteResponse:
        try:
            async with self.sessions.begin() as database:
                user = await lock_account_for_session(database, token_hash)
                session, now = await lock_active_session(database, token_hash)
                check_csrf(session, csrf)
                material = await _owned_material(
                    database, user.id, material_id, include_deleted=True
                )
                path = f"/api/materials/{material.id}"
                previous = await database.get(
                    IdempotencyRow, (user.id, "DELETE", path, idempotency_key)
                )
                refresh_idle_expiration(session, now)
                if previous is not None:
                    if previous.request_hash != request_hash:
                        raise ContractError(
                            "IDEMPOTENCY_CONFLICT", "该幂等键已用于不同的删除请求。"
                        )
                    return DeleteResponse.model_validate(previous.response_body)

                if material.deleted_at is not None:
                    raise ContractError("NOT_FOUND", "资料不存在。")
                await _active_course(database, user.id, material.course_id)
                if self.signer is None:
                    raise ContractError("SERVICE_UNAVAILABLE", "资料删除尚未配置。")
                now = await database.scalar(select(func.clock_timestamp()))
                claims = self.signer.verify(delete_token, now)
                snapshot = await _material_delete_snapshot(database, material, now)
                impact = snapshot.impact
                if (
                    claims is None
                    or (claims.user_id, claims.resource_type, claims.resource_id)
                    != (user.id, "material", material.id)
                    or claims.impact_hash != impact.fingerprint()
                ):
                    raise ContractError("DELETE_PREVIEW_STALE", "删除预览已失效，请重新预览。")
                if claims.revision != material.revision:
                    raise ContractError(
                        "VERSION_CONFLICT",
                        "资料已更新，请重新预览。",
                        details={
                            "expectedRevision": claims.revision,
                            "currentRevision": material.revision,
                        },
                    )
                if impact.knowledge_point_ids:
                    await database.execute(
                        update(KnowledgeSourceRow)
                        .where(
                            KnowledgeSourceRow.current.is_(True),
                            KnowledgeSourceRow.chunk_id.in_(
                                select(MaterialChunkRow.id).where(
                                    MaterialChunkRow.material_id == material.id
                                )
                            ),
                        )
                        .values(current=False)
                    )
                    await database.execute(
                        delete(KnowledgePointRow).where(
                            KnowledgePointRow.course_id == material.course_id,
                            KnowledgePointRow.id.in_(impact.removed_point_ids),
                        )
                    )
                    await database.execute(
                        update(KnowledgePointRow)
                        .where(
                            KnowledgePointRow.course_id == material.course_id,
                            KnowledgePointRow.id.in_(impact.knowledge_point_ids),
                        )
                        .values(revision=KnowledgePointRow.revision + 1)
                    )
                await invalidate_materials(database, [material.id], now)
                user.input_revision += 1
                response = DeleteResponse(
                    resource_type="material",
                    resource_id=material.id,
                    deleted=True,
                    counts=snapshot.counts(),
                    input_revision=user.input_revision,
                    plan_impact=planning_input_impact(
                        impact.affected_task_keys, review_suggested=bool(impact.knowledge_point_ids)
                    ),
                )
                database.add(
                    IdempotencyRow(
                        user_id=user.id,
                        method="DELETE",
                        path=path,
                        key=idempotency_key,
                        request_hash=request_hash,
                        status_code=200,
                        response_body=response.model_dump(mode="json"),
                    )
                )
            await self.cleanup_deleted(material_id)
            return response
        except (InterfaceError, OperationalError):
            raise ContractError("SERVICE_UNAVAILABLE", "数据库暂不可用。", True) from None

    async def cleanup_deleted(self, material_id: str | None = None) -> None:
        try:
            async with self.sessions.begin() as database:
                query = select(MaterialRow).where(
                    MaterialRow.deleted_at.is_not(None), MaterialRow.file_removed_at.is_(None)
                )
                if material_id is not None:
                    query = query.where(MaterialRow.id == material_id)
                rows = (
                    await database.scalars(
                        query.order_by(MaterialRow.deleted_at)
                        .limit(20)
                        .with_for_update(skip_locked=True)
                    )
                ).all()
                for row in rows:
                    try:
                        await self.files.remove(row.id)
                    except OSError as error:
                        logger.warning(
                            "material_file_cleanup_failed error_type=%s", type(error).__name__
                        )
                    else:
                        row.file_removed_at = datetime.now(UTC)
        except (InterfaceError, OperationalError) as error:
            logger.warning("material_file_cleanup_deferred error_type=%s", type(error).__name__)
