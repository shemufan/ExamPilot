import asyncio
import json
import unicodedata
from collections.abc import Callable
from datetime import UTC
from hashlib import sha256
from typing import Protocol
from uuid import UUID, uuid5

import pymupdf
from pydantic import ValidationError
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.errors import ContractError
from app.application.schemas.agent import KnowledgeInput, KnowledgeOutput
from app.application.schemas.agent.common import EvidenceChunk
from app.application.schemas.internal import (
    Checkpoint,
    EmbeddedMaterial,
    JobContext,
    MaterialResult,
    NormalizedKnowledge,
    NormalizedPoint,
    ParsedMaterial,
    ParsedPage,
)
from app.application.workflows.capabilities import StagePayload
from app.domain.contract_types import JobStage
from app.infrastructure.db.models.material_result import (
    KnowledgePointRow,
    KnowledgeSourceRow,
    MaterialCheckpointRow,
    MaterialChunkRow,
    MaterialEmbeddingRow,
    MaterialPageRow,
)
from app.infrastructure.db.repositories.material_jobs import PostgresMaterialJobs
from app.infrastructure.storage.material_files import PrivateMaterialFiles

_PAYLOAD_TYPES = {
    "parse_pages": ParsedMaterial,
    "chunk_embed": EmbeddedMaterial,
    "extract_knowledge": KnowledgeOutput,
}


class PassageEmbedding(Protocol):
    def passages(self, page_text: str) -> list[str]: ...
    def vectors(self, passages: list[str]) -> list[list[float]]: ...


async def _run_local[T](operation: Callable[..., T], *args) -> T:
    task = asyncio.create_task(asyncio.to_thread(operation, *args))
    try:
        return await asyncio.shield(task)
    except asyncio.CancelledError:
        await asyncio.gather(task, return_exceptions=True)
        raise


def _knowledge_key(title: str, chapter: str) -> str:
    fields = [
        " ".join(unicodedata.normalize("NFKC", value).casefold().split())
        for value in (title, chapter)
    ]
    return sha256(json.dumps(fields, ensure_ascii=False).encode("utf-8")).hexdigest()


class PostgresMaterialProcessing:
    def __init__(
        self, jobs: PostgresMaterialJobs, files: PrivateMaterialFiles, embedder: PassageEmbedding
    ) -> None:
        self.jobs = jobs
        self.files = files
        self.embedder = embedder

    async def check_job(self, ctx: JobContext) -> None:
        async with self.jobs.sessions.begin() as database:
            await self.jobs.lock_input(database, ctx)

    def _parse(self, material_id: str, revision: int) -> ParsedMaterial:
        pages, missing = [], []
        try:
            with pymupdf.open(self.files.path(material_id)) as pdf:
                for number, page in enumerate(pdf, start=1):
                    try:
                        text = page.get_text(sort=True).replace("\x00", "").strip()
                    except (RuntimeError, ValueError):
                        text = ""
                    if text:
                        pages.append(ParsedPage(page=number, text=text))
                    else:
                        missing.append(number)
                return ParsedMaterial(
                    material_id=material_id,
                    material_revision=revision,
                    page_count=pdf.page_count,
                    pages=pages,
                    unparsed_pages=missing,
                )
        except (RuntimeError, ValueError, OSError):
            raise ContractError("PDF_PARSE_FAILED", "无法提取可用的 PDF 正文。") from None

    async def parse_material(
        self, ctx: JobContext, material_id: str, material_revision: int
    ) -> ParsedMaterial:
        async with self.jobs.sessions.begin() as database:
            _, material, _ = await self.jobs.lock_input(database, ctx)
            if (material.id, material.revision) != (material_id, material_revision):
                raise ContractError("INPUT_CHANGED", "资料修订已变化。")
            page_count = material.page_count
        parsed = await _run_local(self._parse, material_id, material_revision)
        if parsed.page_count != page_count:
            raise ContractError("PDF_PARSE_FAILED", "文件页数与上传记录不一致。")
        return parsed

    def _embed(self, parsed: ParsedMaterial) -> tuple[list[EvidenceChunk], list[list[float]]]:
        chunks = [
            EvidenceChunk(
                chunk_id=str(
                    uuid5(
                        UUID(parsed.material_id), f"{parsed.material_revision}:{page.page}:{index}"
                    )
                ),
                material_id=parsed.material_id,
                page=page.page,
                text=text,
            )
            for page in parsed.pages
            for index, text in enumerate(self.embedder.passages(page.text))
        ]
        return chunks, self.embedder.vectors([chunk.text for chunk in chunks])

    async def embed_pages(self, ctx: JobContext, parsed: ParsedMaterial) -> EmbeddedMaterial:
        await self.check_job(ctx)
        try:
            chunks, vectors = await _run_local(self._embed, parsed)
        except ContractError:
            raise
        except Exception:
            raise ContractError("EMBEDDING_FAILED", "本地 E5 无法处理本次资料。") from None
        if not chunks or len(chunks) != len(vectors):
            raise ContractError("EMBEDDING_FAILED", "资料片段与向量的数量不一致。")
        async with self.jobs.sessions.begin() as database:
            await self.jobs.lock_input(database, ctx)
            await database.execute(
                delete(MaterialEmbeddingRow).where(MaterialEmbeddingRow.job_id == ctx.job_id)
            )
            await database.execute(
                insert(MaterialEmbeddingRow),
                [
                    {"job_id": ctx.job_id, "chunk_id": chunk.chunk_id, "vector": vector}
                    for chunk, vector in zip(chunks, vectors, strict=True)
                ],
            )
        return EmbeddedMaterial(
            material_id=parsed.material_id,
            material_revision=parsed.material_revision,
            chunks=chunks,
            unparsed_pages=parsed.unparsed_pages,
        )

    async def load_material_pages(self, ctx: JobContext, material_id: str) -> ParsedMaterial:
        async with self.jobs.sessions.begin() as database:
            _, material, _ = await self.jobs.lock_input(database, ctx)
            if material_id != material.id:
                raise ContractError("INPUT_CHANGED", "资料超出本次任务范围。")
            return await self._stage_result(database, ctx, "parse_pages", ParsedMaterial)

    async def normalize_knowledge(
        self, ctx: JobContext, inputs: list[KnowledgeInput], outputs: list[KnowledgeOutput]
    ) -> NormalizedKnowledge:
        await self.check_job(ctx)
        points: dict[str, NormalizedPoint] = {}
        for batch, output in zip(inputs, outputs, strict=True):
            allowed = {chunk.chunk_id for chunk in batch.page_chunks}
            for candidate in output.knowledge_points:
                if not set(candidate.source_chunk_ids) <= allowed:
                    raise ContractError("INVALID_SOURCE", "知识点引用超出本批资料片段。")
                title, chapter, description = (
                    text.replace("\x00", "").strip()
                    for text in (candidate.title, candidate.chapter, candidate.description)
                )
                if not title or not chapter or not description:
                    raise ContractError("MODEL_OUTPUT_INVALID", "知识点缺少可保存的内容。")
                key = _knowledge_key(title, chapter)
                if key not in points:
                    points[key] = NormalizedPoint(
                        knowledge_point_id=str(uuid5(UUID(batch.course_id), key)),
                        title=title,
                        chapter=chapter,
                        description=description,
                        source_chunk_ids=candidate.source_chunk_ids.copy(),
                    )
                else:
                    point = points[key]
                    point.source_chunk_ids = sorted(
                        set(point.source_chunk_ids) | set(candidate.source_chunk_ids)
                    )
        return NormalizedKnowledge(
            material_id=ctx.allowed_material_id,
            material_revision=ctx.input_revision,
            knowledge_points=list(points.values()),
        )

    async def store_stage_payload(
        self, ctx: JobContext, stage: JobStage, input_hash: str, payload: StagePayload
    ) -> str:
        async with self.jobs.sessions.begin() as database:
            await self.jobs.lock_input(database, ctx)
            values = {
                "generation": ctx.generation,
                "payload": payload.model_dump(mode="json"),
                "completed_at": None,
            }
            await database.execute(
                insert(MaterialCheckpointRow)
                .values(
                    job_id=ctx.job_id,
                    stage=stage,
                    input_hash=input_hash,
                    **values,
                )
                .on_conflict_do_update(
                    index_elements=["job_id", "stage", "input_hash"], set_=values
                )
            )
        return input_hash

    async def save_checkpoint(self, ctx: JobContext, checkpoint: Checkpoint) -> None:
        async with self.jobs.sessions.begin() as database:
            _, _, now = await self.jobs.lock_input(database, ctx)
            row = await database.get(
                MaterialCheckpointRow, (ctx.job_id, checkpoint.stage, checkpoint.input_hash)
            )
            if (
                row is None
                or row.generation != ctx.generation
                or row.input_hash != checkpoint.payload_ref
            ):
                raise ContractError("INPUT_CHANGED", "检查点不属于当前任务代次。")
            row.completed_at = now.astimezone(UTC).replace(microsecond=0)

    async def load_checkpoint(
        self, ctx: JobContext, stage: JobStage, input_hash: str
    ) -> Checkpoint | None:
        async with self.jobs.sessions.begin() as database:
            await self.jobs.lock_input(database, ctx)
            row = await database.get(MaterialCheckpointRow, (ctx.job_id, stage, input_hash))
            if row is None or row.completed_at is None:
                return None
            return Checkpoint(
                stage=stage,
                input_hash=input_hash,
                generation=row.generation,
                payload_ref=row.input_hash,
                completed_at=row.completed_at.astimezone(UTC),
            )

    async def load_stage_payload(
        self, ctx: JobContext, checkpoint: Checkpoint
    ) -> StagePayload | None:
        async with self.jobs.sessions.begin() as database:
            await self.jobs.lock_input(database, ctx)
            row = await database.get(
                MaterialCheckpointRow, (ctx.job_id, checkpoint.stage, checkpoint.input_hash)
            )
            expected = _PAYLOAD_TYPES.get(checkpoint.stage)
            if (
                row is None
                or row.completed_at is None
                or row.generation != checkpoint.generation
                or expected is None
            ):
                return None
            try:
                return expected.model_validate(row.payload)
            except ValidationError:
                return None

    async def _stage_result[T](
        self, database: AsyncSession, ctx: JobContext, stage: str, expected: type[T]
    ) -> T:
        row = await database.scalar(
            select(MaterialCheckpointRow)
            .where(
                MaterialCheckpointRow.job_id == ctx.job_id,
                MaterialCheckpointRow.stage == stage,
                MaterialCheckpointRow.generation <= ctx.generation,
                MaterialCheckpointRow.completed_at.is_not(None),
            )
            .order_by(MaterialCheckpointRow.completed_at.desc())
            .limit(1)
        )
        if row is None:
            raise ContractError("INPUT_CHANGED", "缺少本次任务的已完成检查点。")
        return expected.model_validate(row.payload)

    async def publish_material_result(
        self, ctx: JobContext, normalized: NormalizedKnowledge
    ) -> MaterialResult:
        async with self.jobs.sessions.begin() as database:
            job, material, slot, user = await self.jobs.lock_publication(database, ctx)
            parsed = await self._stage_result(database, ctx, "parse_pages", ParsedMaterial)
            embedded = await self._stage_result(database, ctx, "chunk_embed", EmbeddedMaterial)
            if any(
                (item.material_id, item.material_revision) != (material.id, material.revision)
                for item in (parsed, embedded, normalized)
            ):
                raise ContractError("INPUT_CHANGED", "发布资料修订已变化。")
            stored = await database.execute(
                select(MaterialEmbeddingRow.chunk_id, MaterialEmbeddingRow.vector).where(
                    MaterialEmbeddingRow.job_id == ctx.job_id
                )
            )
            vectors = dict(stored.tuples().all())
            if {chunk.chunk_id for chunk in embedded.chunks} != set(vectors):
                raise ContractError("EMBEDDING_FAILED", "待发布的向量与片段不一致。")
            await database.execute(
                insert(MaterialPageRow),
                [
                    {"material_id": material.id, "page": page.page, "text": page.text}
                    for page in parsed.pages
                ],
            )
            await database.execute(
                insert(MaterialChunkRow),
                [
                    {
                        "id": chunk.chunk_id,
                        "material_id": material.id,
                        "page": chunk.page,
                        "ordinal": index,
                        "text": chunk.text,
                        "embedding": vectors[chunk.chunk_id],
                        "valid": True,
                    }
                    for index, chunk in enumerate(embedded.chunks)
                ],
            )
            for point in normalized.knowledge_points:
                if not set(point.source_chunk_ids) <= set(vectors):
                    raise ContractError("INVALID_SOURCE", "待发布知识点引用了不属于本资料的片段。")
                new_point = insert(KnowledgePointRow).values(
                    id=point.knowledge_point_id,
                    course_id=material.course_id,
                    normalized_key=_knowledge_key(point.title, point.chapter),
                    title=point.title,
                    chapter=point.chapter,
                    description=point.description,
                    revision=1,
                )
                point_id = await database.scalar(
                    new_point.on_conflict_do_update(
                        index_elements=["course_id", "normalized_key"],
                        set_={"revision": KnowledgePointRow.revision + 1},
                    ).returning(KnowledgePointRow.id)
                )
                await database.execute(
                    insert(KnowledgeSourceRow)
                    .values(
                        [
                            {"knowledge_point_id": point_id, "chunk_id": chunk_id}
                            for chunk_id in point.source_chunk_ids
                        ]
                    )
                    .on_conflict_do_nothing()
                )
            await self.jobs.lock_input(database, ctx)
            material.status = "ready"
            material.unparsed_pages = parsed.unparsed_pages
            user.input_revision += 1
            self.jobs.publish_success(job, slot)
            await database.execute(
                delete(MaterialCheckpointRow).where(MaterialCheckpointRow.job_id == job.id)
            )
            await database.execute(
                delete(MaterialEmbeddingRow).where(MaterialEmbeddingRow.job_id == job.id)
            )
            return MaterialResult(
                type="material", material_id=material.id, unparsed_pages=parsed.unparsed_pages
            )
