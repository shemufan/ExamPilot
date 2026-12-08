from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from datetime import datetime
from hashlib import sha256
from json import dumps
from typing import Protocol
from uuid import uuid4

from anyio.to_thread import run_sync
from pydantic import ValidationError
from sqlalchemy import String, cast, delete, func, select
from sqlalchemy.dialects.postgresql import aggregate_order_by, insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.application.agents.assessment.validation import direct_sources_by_point, validate_questions
from app.application.errors import ContractError
from app.application.schemas.agent import AssessmentInput, AssessmentOutput
from app.application.schemas.agent.assessment import QuestionAllocation, ValidatedQuestion
from app.application.schemas.agent.common import EvidenceChunk, KnowledgeRef
from app.application.schemas.internal import (
    AssessmentResult,
    AssessmentWorkflowRequest,
    Checkpoint,
    JobContext,
    SearchResult,
    ValidatedAssessment,
)
from app.application.workflows.capabilities import AssessmentBatchPlan, StagePayload
from app.domain.assessments import allocate_questions
from app.domain.contract_types import AssessmentKind, JobStage
from app.infrastructure.db.models.assessment import (
    AssessmentJobRow,
    AssessmentQuestionRow,
    AssessmentRow,
)
from app.infrastructure.db.models.course import CourseRow
from app.infrastructure.db.models.job import JobRow
from app.infrastructure.db.models.material_result import (
    AiSlotRow,
    KnowledgePointRow,
    KnowledgeSourceRow,
    MaterialCheckpointRow,
    MaterialChunkRow,
)
from app.infrastructure.db.models.model_consent import ModelConsentRow
from app.infrastructure.db.models.user import UserRow
from app.infrastructure.db.repositories.materials import _canonical_uuid, published_chunk_query

_CHUNKS_PER_POINT = 5
_BATCH_SIZE = 10
_BATCH_CHUNKS = 40
_BATCH_TOKENS = 12_000
_STAGE = "generate_questions"


class AssessmentEmbedding(Protocol):
    def query_vector(self, text: str) -> list[float]: ...
    def token_count(self, text: str) -> int: ...


class AssessmentJobStore(Protocol):
    sessions: async_sessionmaker

    async def lock_assessment_input(
        self, database: AsyncSession, ctx: JobContext
    ) -> tuple[JobRow, AssessmentJobRow, CourseRow]: ...
    async def search_published_chunks(
        self, ctx: JobContext, course_id: str, vector: list[float], top_k: int
    ) -> SearchResult: ...
    async def _slot(self, database: AsyncSession, job_id: str) -> AiSlotRow | None: ...
    def publish_success(self, job: JobRow, slot: AiSlotRow) -> None: ...


@dataclass(frozen=True)
class AssessmentScope:
    points: dict[str, KnowledgeRef]
    evidence: dict[str, EvidenceChunk]
    corpus_revision: str

    def fingerprint(self) -> str:
        payload = {
            "points": [point.model_dump(mode="json") for point in self.points.values()],
            "corpus_revision": self.corpus_revision,
        }
        encoded = dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
        return sha256(encoded).hexdigest()


async def assessment_scope(
    database: AsyncSession, course: CourseRow, selected: list[str]
) -> AssessmentScope:
    points_query = (
        select(KnowledgePointRow)
        .where(
            KnowledgePointRow.course_id == course.id,
            KnowledgePointRow.included.is_(True),
        )
        .order_by(KnowledgePointRow.chapter, KnowledgePointRow.title, KnowledgePointRow.id)
    )
    if selected:
        if not all(_canonical_uuid(point_id) for point_id in selected):
            raise ContractError(
                "INSUFFICIENT_EVIDENCE", "选中的知识点缺少有效来源或不在复习范围内。"
            )
        points_query = points_query.where(KnowledgePointRow.id.in_(selected))
    points = {point.id: point for point in await database.scalars(points_query)}
    published = published_chunk_query(course.user_id, course.id).subquery()
    ranked = (
        select(
            KnowledgeSourceRow.knowledge_point_id,
            published,
            func.row_number()
            .over(partition_by=KnowledgeSourceRow.knowledge_point_id, order_by=published.c.id)
            .label("rank"),
        )
        .join_from(KnowledgeSourceRow, published, published.c.id == KnowledgeSourceRow.chunk_id)
        .where(
            KnowledgeSourceRow.current.is_(True), KnowledgeSourceRow.knowledge_point_id.in_(points)
        )
        .subquery()
    )
    rows = await database.execute(
        select(ranked)
        .where(ranked.c.rank <= _CHUNKS_PER_POINT)
        .order_by(ranked.c.knowledge_point_id, ranked.c.rank)
    )
    evidence = {}
    links: dict[str, list[str]] = {}
    for row in rows:
        evidence[row.id] = EvidenceChunk(
            chunk_id=row.id, material_id=row.material_id, page=row.page, text=row.text
        )
        links.setdefault(row.knowledge_point_id, []).append(row.id)
    point_ids = selected or [point_id for point_id in points if point_id in links]
    if not point_ids or any(point_id not in links for point_id in point_ids):
        raise ContractError("INSUFFICIENT_EVIDENCE", "选中的知识点缺少有效来源或不在复习范围内。")
    # Supplemental retrieval can draw from any published chunk of this course.
    corpus_revision = await database.scalar(
        select(
            func.md5(
                func.string_agg(
                    cast(published.c.id, String), aggregate_order_by(",", published.c.id)
                )
            )
        )
    )
    return AssessmentScope(
        {
            point_id: KnowledgeRef(
                knowledge_point_id=point_id,
                course_id=course.id,
                title=points[point_id].title,
                chapter=points[point_id].chapter,
                description=points[point_id].description,
                source_chunk_ids=links[point_id],
                origin=points[point_id].origin,
                included=True,
            )
            for point_id in point_ids
        },
        evidence,
        corpus_revision or "",
    )


async def require_assessment_consent(
    database: AsyncSession,
    user_id: str,
    course_id: str,
    consent_id: str,
    now: datetime,
) -> None:
    consent = (
        await database.get(ModelConsentRow, consent_id) if _canonical_uuid(consent_id) else None
    )
    details = {"purpose": "assessment_generation", "courseIds": [course_id]}
    if (
        consent is None
        or consent.user_id != user_id
        or consent.course_ids != [course_id]
        or consent.purpose != "assessment_generation"
        or consent.expires_at <= now
        or set(consent.data_categories) != {"course_text", "source_metadata", "knowledge_summary"}
    ):
        raise ContractError("MODEL_CONSENT_REQUIRED", "请先授权生成该课程的测验。", details=details)
    if consent.revoked_at is not None:
        raise ContractError("MODEL_CONSENT_REVOKED", "出题授权已撤销。", details=details)


async def checked_scope(
    database: AsyncSession, course: CourseRow, detail: AssessmentJobRow
) -> AssessmentScope:
    try:
        scope = await assessment_scope(database, course, detail.knowledge_point_ids)
    except ContractError as error:
        if error.code != "INSUFFICIENT_EVIDENCE":
            raise
        raise ContractError("INPUT_CHANGED", "出题范围或来源已失效。") from error
    if detail.evidence_hash != scope.fingerprint():
        raise ContractError("INPUT_CHANGED", "出题范围或来源已变化。")
    return scope


def build_assessment_batches(
    course_id: str,
    kind: AssessmentKind,
    quotas: dict[str, int],
    scope: AssessmentScope,
    ranked: dict[str, list[str]],
    token_count: dict[str, int],
) -> AssessmentBatchPlan:
    agenda = [point_id for point_id, count in quotas.items() for _ in range(count)]
    batches = []
    for start in range(0, len(agenda), _BATCH_SIZE):
        counts = Counter(agenda[start : start + _BATCH_SIZE])
        # Every point in a batch starts with a directly linked source.
        chosen = {scope.points[point_id].source_chunk_ids[0]: None for point_id in counts}
        used_tokens = sum(token_count[chunk_id] for chunk_id in chosen)
        if used_tokens > _BATCH_TOKENS:
            raise ContractError("INSUFFICIENT_EVIDENCE", "该批必要来源超过允许的文本长度。")
        for point_id in counts:
            for chunk_id in ranked[point_id]:
                if chunk_id in chosen:
                    continue
                size = token_count[chunk_id]
                if len(chosen) < _BATCH_CHUNKS and used_tokens + size <= _BATCH_TOKENS:
                    chosen[chunk_id] = None
                    used_tokens += size
        batches.append(
            AssessmentInput(
                schema_version="1.0",
                course_id=course_id,
                kind=kind,
                question_count=sum(counts.values()),
                knowledge_points=[scope.points[point_id] for point_id in counts],
                evidence_chunks=[scope.evidence[chunk_id] for chunk_id in chosen],
                question_allocations=[
                    QuestionAllocation(knowledge_point_id=point_id, count=count)
                    for point_id, count in counts.items()
                ],
            )
        )
    allocations = tuple(
        QuestionAllocation(knowledge_point_id=point_id, count=count)
        for point_id, count in quotas.items()
    )
    return AssessmentBatchPlan(allocations, tuple(batches))


class PostgresAssessmentProcessing:
    def __init__(self, jobs: AssessmentJobStore, embedder: AssessmentEmbedding) -> None:
        self.jobs = jobs
        self.embedder = embedder

    async def workflow_request(self, ctx: JobContext) -> AssessmentWorkflowRequest:
        async with self.jobs.sessions.begin() as database:
            _, detail, _ = await self.jobs.lock_assessment_input(database, ctx)
            return AssessmentWorkflowRequest(
                kind="assessment_generation",
                assessment_kind=detail.kind,
                course_id=detail.course_id,
                knowledge_point_ids=detail.knowledge_point_ids,
                question_count=detail.question_count,
            )

    async def check_job(self, ctx: JobContext) -> None:
        async with self.jobs.sessions.begin() as database:
            await self.jobs.lock_assessment_input(database, ctx)

    async def load_assessment_batches(
        self,
        ctx: JobContext,
        course_id: str,
        knowledge_point_ids: list[str],
        question_count: int,
        kind: AssessmentKind,
    ) -> AssessmentBatchPlan:
        async with self.jobs.sessions.begin() as database:
            _, detail, course = await self.jobs.lock_assessment_input(database, ctx)
            if (course_id, knowledge_point_ids, question_count, kind) != (
                detail.course_id,
                detail.knowledge_point_ids,
                detail.question_count,
                detail.kind,
            ):
                raise ContractError("INPUT_CHANGED", "出题请求已变化。")
            scope = await checked_scope(database, course, detail)
        quotas = allocate_questions(list(scope.points), question_count)
        ranked = {}
        for point_id in quotas:
            point = scope.points[point_id]
            vector = await run_sync(
                self.embedder.query_vector, f"{point.title} {point.description}"
            )
            hits = await self.jobs.search_published_chunks(
                ctx, course_id, vector, _CHUNKS_PER_POINT
            )
            for hit in hits.items:
                scope.evidence[hit.chunk_id] = EvidenceChunk(
                    chunk_id=hit.chunk_id,
                    material_id=hit.material_id,
                    page=hit.page,
                    text=hit.text,
                )
            ranked[point_id] = list(
                dict.fromkeys(
                    [
                        point.source_chunk_ids[0],
                        *(hit.chunk_id for hit in hits.items),
                        *point.source_chunk_ids[1:],
                    ]
                )
            )[:_CHUNKS_PER_POINT]
        used = {chunk_id for ids in ranked.values() for chunk_id in ids}
        lengths = await run_sync(
            lambda: {
                chunk_id: self.embedder.token_count(scope.evidence[chunk_id].text)
                for chunk_id in used
            }
        )
        return build_assessment_batches(course_id, kind, quotas, scope, ranked, lengths)

    async def validate_assessment(
        self,
        ctx: JobContext,
        inputs: list[AssessmentInput],
        outputs: list[AssessmentOutput],
    ) -> ValidatedAssessment:
        await self.check_job(ctx)
        questions = []
        for batch, output in zip(inputs, outputs, strict=True):
            evidence_ids = {chunk.chunk_id for chunk in batch.evidence_chunks}
            source_ids = direct_sources_by_point(batch, evidence_ids)
            validate_questions(batch, output, evidence_ids, source_ids)
            questions.extend(
                ValidatedQuestion(question_id=str(uuid4()), **q.model_dump(exclude={"local_key"}))
                for q in output.questions
            )
        return ValidatedAssessment(
            course_id=inputs[0].course_id,
            kind=inputs[0].kind,
            question_count=len(questions),
            questions=questions,
        )

    async def load_checkpoint(
        self, ctx: JobContext, stage: str, input_hash: str
    ) -> Checkpoint | None:
        async with self.jobs.sessions.begin() as database:
            await self.jobs.lock_assessment_input(database, ctx)
            row = await database.get(MaterialCheckpointRow, (ctx.job_id, stage, input_hash))
            if stage != _STAGE or row is None or row.completed_at is None:
                return None
            return Checkpoint(
                stage=_STAGE,
                input_hash=input_hash,
                payload_ref=input_hash,
                completed_at=row.completed_at.replace(microsecond=0),
                generation=row.generation,
            )

    async def store_stage_payload(
        self,
        ctx: JobContext,
        stage: JobStage,
        input_hash: str,
        payload: StagePayload,
    ) -> str:
        if stage != _STAGE or not isinstance(payload, AssessmentOutput):
            raise ContractError("INTERNAL_ERROR", "出题检查点载荷与阶段不符。")
        async with self.jobs.sessions.begin() as database:
            await self.jobs.lock_assessment_input(database, ctx)
            value = payload.model_dump(mode="json")
            await database.execute(
                insert(MaterialCheckpointRow)
                .values(
                    job_id=ctx.job_id,
                    stage=stage,
                    input_hash=input_hash,
                    generation=ctx.generation,
                    payload=value,
                    completed_at=None,
                )
                .on_conflict_do_update(
                    index_elements=["job_id", "stage", "input_hash"],
                    set_={"generation": ctx.generation, "payload": value, "completed_at": None},
                )
            )
        return input_hash

    async def save_checkpoint(self, ctx: JobContext, checkpoint: Checkpoint) -> None:
        async with self.jobs.sessions.begin() as database:
            await self.jobs.lock_assessment_input(database, ctx)
            row = await database.get(
                MaterialCheckpointRow, (ctx.job_id, checkpoint.stage, checkpoint.input_hash)
            )
            if (
                row is None
                or row.generation != ctx.generation
                or checkpoint.payload_ref != row.input_hash
            ):
                raise ContractError("INPUT_CHANGED", "出题检查点已变化。")
            row.completed_at = checkpoint.completed_at

    async def load_stage_payload(
        self, ctx: JobContext, checkpoint: Checkpoint
    ) -> AssessmentOutput | None:
        if checkpoint.stage != _STAGE or checkpoint.payload_ref != checkpoint.input_hash:
            return None
        async with self.jobs.sessions.begin() as database:
            await self.jobs.lock_assessment_input(database, ctx)
            row = await database.get(
                MaterialCheckpointRow, (ctx.job_id, _STAGE, checkpoint.input_hash)
            )
            if row is None or row.completed_at is None or row.generation != checkpoint.generation:
                return None
            try:
                return AssessmentOutput.model_validate(row.payload)
            except ValidationError:
                return None

    async def publish_assessment(
        self, ctx: JobContext, validated: ValidatedAssessment
    ) -> AssessmentResult:
        async with self.jobs.sessions.begin() as database:
            user = await database.get(UserRow, ctx.user_id, with_for_update=True)
            if user is None:
                raise ContractError("INPUT_CHANGED", "无法复核发布资格。")
            slot = await self.jobs._slot(database, ctx.job_id)
            if slot is None:
                prior = await database.scalar(
                    select(AssessmentRow).where(
                        AssessmentRow.job_id == ctx.job_id,
                        AssessmentRow.course_id.in_(ctx.allowed_course_ids),
                    )
                )
                if prior is not None:
                    course = await database.get(CourseRow, prior.course_id)
                    if (
                        course is not None
                        and course.user_id == ctx.user_id
                        and course.deleted_at is None
                    ):
                        return AssessmentResult(type="assessment", assessment_id=prior.id)
                raise ContractError("INPUT_CHANGED", "无法复核发布资格。")
            job, detail, course = await self.jobs.lock_assessment_input(database, ctx)
            scope = await checked_scope(database, course, detail)
            expected = allocate_questions(list(scope.points), detail.question_count)
            if (validated.course_id, validated.kind, validated.question_count) != (
                course.id,
                detail.kind,
                detail.question_count,
            ) or Counter(q.knowledge_point_id for q in validated.questions) != expected:
                raise ContractError("MODEL_OUTPUT_INVALID", "试卷范围或题量与任务不符。")
            ids = {chunk_id for q in validated.questions for chunk_id in q.source_chunk_ids}
            source_rows = await database.execute(
                published_chunk_query(ctx.user_id, course.id).where(MaterialChunkRow.id.in_(ids))
            )
            refs = {
                row.id: {
                    "chunkId": row.id,
                    "materialId": row.material_id,
                    "fileName": row.file_name,
                    "page": row.page,
                    "valid": True,
                }
                for row in source_rows
            }
            if set(refs) != ids:
                raise ContractError("INVALID_SOURCE", "试卷包含已失效的来源。")
            assessment_id = str(uuid4())
            database.add(
                AssessmentRow(
                    id=assessment_id,
                    job_id=job.id,
                    course_id=course.id,
                    kind=detail.kind,
                    status="ready",
                    question_count=detail.question_count,
                    revision=1,
                    created_at=await database.scalar(select(func.clock_timestamp())),
                )
            )
            await database.flush()
            database.add_all(
                [
                    AssessmentQuestionRow(
                        id=question.question_id,
                        assessment_id=assessment_id,
                        knowledge_point_id=question.knowledge_point_id,
                        position=position,
                        stem=question.stem,
                        options=[
                            {"id": option.option_id, "text": option.text}
                            for option in question.options
                        ],
                        correct_option_id=question.correct_option_id,
                        explanation=question.explanation,
                        sources=[refs[chunk_id] for chunk_id in question.source_chunk_ids],
                        validity="valid",
                    )
                    for position, question in enumerate(validated.questions)
                ]
            )
            if detail.kind == "diagnostic" and course.diagnostic_decision not in {
                "participating",
                "completed",
            }:
                course.diagnostic_decision = "participating"
                course.revision += 1
            await database.execute(
                delete(MaterialCheckpointRow).where(MaterialCheckpointRow.job_id == job.id)
            )
            self.jobs.publish_success(job, slot)
            return AssessmentResult(type="assessment", assessment_id=assessment_id)
