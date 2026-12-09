from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy import delete, func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import InterfaceError, OperationalError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.application.errors import ContractError
from app.application.schemas.agent.common import SourceRef
from app.application.schemas.internal import (
    JobContext,
    SearchChunk,
    SearchResult,
    WorkflowCancelled,
    WorkflowFailed,
)
from app.application.tool_gateway.materials import MATERIAL_TOOL_LIMIT
from app.domain.contract_types import JsonDetails
from app.infrastructure.db.models.assessment import AssessmentJobRow
from app.infrastructure.db.models.course import CourseRow
from app.infrastructure.db.models.course_question import CourseQuestionRow
from app.infrastructure.db.models.job import JobRow, JobToolEvidenceRow
from app.infrastructure.db.models.material import MaterialRow
from app.infrastructure.db.models.material_result import (
    AiSlotRow,
    MaterialCheckpointRow,
    MaterialChunkRow,
)
from app.infrastructure.db.models.plan import PlanJobRow
from app.infrastructure.db.models.user import UserRow
from app.infrastructure.db.repositories.assessment_processing import (
    checked_scope,
    require_assessment_consent,
)
from app.infrastructure.db.repositories.course_questions import (
    course_question_sources,
    require_course_question_consent,
)
from app.infrastructure.db.repositories.materials import (
    published_chunk_query,
    require_material_consent,
)
from app.infrastructure.db.repositories.plan_data import (
    PLAN_BUDGET_MICROS,
    PLAN_JOB_KINDS,
    active_version,
    require_plan_consent,
)

MATERIAL_BUDGET_MICROS = 1_000_000
COURSE_QUESTION_BUDGET_MICROS = 100_000
_LEASE = timedelta(seconds=60)
_ATTEMPT_LIMIT = 3
_MAX_AUTO_RETRY_DELAY = 30


def job_budget(assessment: AssessmentJobRow | None, kind: str = "material_processing") -> int:
    if kind in PLAN_JOB_KINDS:
        return PLAN_BUDGET_MICROS
    if kind == "course_question":
        return COURSE_QUESTION_BUDGET_MICROS
    return 50_000 * assessment.question_count if assessment is not None else MATERIAL_BUDGET_MICROS


def has_retry_capacity(job: JobRow, assessment: AssessmentJobRow | None = None) -> bool:
    return job.attempt < _ATTEMPT_LIMIT and job.spent_micros < job_budget(assessment, job.kind)


def job_cancelled_error(request_id: str) -> JsonDetails:
    return {
        "code": "JOB_CANCELLED",
        "message": "任务已取消。",
        "details": {},
        "retryable": False,
        "requestId": request_id,
    }


def _release(slot: AiSlotRow) -> None:
    slot.job_id = None
    slot.lease_expires_at = None


def _finish_job(job: JobRow, slot: AiSlotRow) -> None:
    job.lease_owner = None
    job.lease_expires_at = None
    _release(slot)


def _start_job(job: JobRow, slot: AiSlotRow, now: datetime, owner: str) -> None:
    if job.attempt:
        job.generation += 1
    else:
        job.generation = max(1, job.generation)
    job.attempt += 1
    job.status = "running"
    job.error = None
    job.lease_owner = owner
    job.lease_expires_at = now + _LEASE
    slot.job_id = job.id
    slot.lease_expires_at = job.lease_expires_at


class PostgresMaterialJobs:
    def __init__(self, sessions: async_sessionmaker) -> None:
        self.sessions = sessions

    async def claim(self, owner: str) -> JobContext | None:
        async with self.sessions.begin() as database:
            now = await database.scalar(select(func.clock_timestamp()))
            slot = await database.scalar(
                select(AiSlotRow)
                .where(
                    or_(
                        AiSlotRow.job_id.is_(None),
                        AiSlotRow.lease_expires_at <= now,
                    )
                )
                .order_by(AiSlotRow.job_id.is_(None), AiSlotRow.id)
                .limit(1)
                .with_for_update(skip_locked=True)
            )
            if slot is None:
                return None

            if slot.job_id is not None:
                job = await database.get(JobRow, slot.job_id, with_for_update=True)
                if job is None or job.status != "running":
                    _release(slot)
                    return None
            else:
                job = await database.scalar(
                    select(JobRow)
                    .where(
                        JobRow.status == "pending",
                        JobRow.available_at <= now,
                    )
                    .order_by(JobRow.created_at, JobRow.id)
                    .limit(1)
                    .with_for_update(skip_locked=True)
                )
            if job is None:
                return None

            if job.kind == "assessment_generation":
                return await self._claim_assessment(database, job, slot, owner)
            if job.kind == "course_question":
                return await self._claim_course_question(database, job, slot, owner)
            if job.kind in PLAN_JOB_KINDS:
                return await self._claim_plan(database, job, slot, owner)

            material = await database.get(MaterialRow, job.material_id, with_for_update=True)
            if material is None or material.deleted_at is not None or job.cancel_requested:
                job.status = "cancelled"
                job.error = job_cancelled_error(job.id)
                if (
                    material is not None
                    and material.deleted_at is None
                    and material.revision == job.material_revision
                ):
                    material.status = "failed"
                _finish_job(job, slot)
                return None
            if material.revision != job.material_revision or job.attempt >= _ATTEMPT_LIMIT:
                job.status = "failed"
                job.error = {"code": "INPUT_CHANGED", "message": "任务已失效或执行次数已用完。"}
                if material.revision == job.material_revision:
                    material.status = "failed"
                _finish_job(job, slot)
                return None

            now = await database.scalar(select(func.clock_timestamp()))
            _start_job(job, slot, now, owner)
            material.status = "processing"
            return JobContext(
                job_id=job.id,
                user_id=material.user_id,
                kind="material_processing",
                allowed_course_ids=[material.course_id],
                allowed_material_id=material.id,
                consent_id=job.consent_id,
                input_revision=job.material_revision,
                generation=job.generation,
                attempt=job.attempt,
                lease_owner=owner,
                schema_version="1.0",
                budget_micros=MATERIAL_BUDGET_MICROS,
                spent_micros=job.spent_micros,
                cancel_requested=False,
            )

    async def _claim_assessment(
        self,
        database: AsyncSession,
        job: JobRow,
        slot: AiSlotRow,
        owner: str,
    ) -> JobContext | None:
        detail = await database.get(AssessmentJobRow, job.id)
        course = await database.get(CourseRow, detail.course_id) if detail is not None else None
        if (
            detail is None
            or course is None
            or course.deleted_at is not None
            or job.cancel_requested
        ):
            job.status = "cancelled"
            job.error = job_cancelled_error(job.id)
            _finish_job(job, slot)
            return None
        if detail.course_revision != course.revision or job.attempt >= _ATTEMPT_LIMIT:
            job.status = "failed"
            job.error = {"code": "INPUT_CHANGED", "message": "出题输入已变化或执行次数已用完。"}
            _finish_job(job, slot)
            return None
        now = await database.scalar(select(func.clock_timestamp()))
        _start_job(job, slot, now, owner)
        return JobContext(
            job_id=job.id,
            user_id=course.user_id,
            kind="assessment_generation",
            allowed_course_ids=[course.id],
            allowed_material_id=None,
            consent_id=job.consent_id,
            input_revision=detail.course_revision,
            generation=job.generation,
            attempt=job.attempt,
            lease_owner=owner,
            schema_version="1.0",
            budget_micros=job_budget(detail),
            spent_micros=job.spent_micros,
            cancel_requested=False,
        )

    async def _claim_course_question(
        self, database: AsyncSession, job: JobRow, slot: AiSlotRow, owner: str
    ) -> JobContext | None:
        detail = await database.get(CourseQuestionRow, job.id)
        course = await database.get(CourseRow, detail.course_id) if detail is not None else None
        if course is None or course.deleted_at is not None or job.cancel_requested:
            job.status = "cancelled"
            job.error = job_cancelled_error(job.id)
            _finish_job(job, slot)
            return None
        if detail.course_revision != course.revision or job.attempt >= _ATTEMPT_LIMIT:
            job.status = "failed"
            job.error = {"code": "INPUT_CHANGED", "message": "答疑输入已变化或执行次数已用完。"}
            _finish_job(job, slot)
            return None
        now = await database.scalar(select(func.clock_timestamp()))
        _start_job(job, slot, now, owner)
        detail.stage = "load_scope"
        return JobContext(
            job_id=job.id,
            user_id=course.user_id,
            kind="course_question",
            allowed_course_ids=[course.id],
            allowed_material_id=None,
            consent_id=job.consent_id,
            input_revision=detail.course_revision,
            generation=job.generation,
            attempt=job.attempt,
            lease_owner=owner,
            schema_version="1.0",
            budget_micros=COURSE_QUESTION_BUDGET_MICROS,
            spent_micros=job.spent_micros,
            cancel_requested=False,
        )

    async def _slot(self, database: AsyncSession, job_id: str) -> AiSlotRow | None:
        return await database.scalar(
            select(AiSlotRow).where(AiSlotRow.job_id == job_id).with_for_update()
        )

    async def _claim_plan(
        self,
        database: AsyncSession,
        job: JobRow,
        slot: AiSlotRow,
        owner: str,
    ) -> JobContext | None:
        detail = await database.get(PlanJobRow, job.id)
        user = await database.get(UserRow, detail.user_id) if detail else None
        if job.cancel_requested:
            job.status = "cancelled"
            job.error = job_cancelled_error(job.id)
            _finish_job(job, slot)
            return None
        if (
            user is None
            or detail.input_revision != user.input_revision
            or not has_retry_capacity(job)
        ):
            job.status = "failed"
            job.error = {"code": "INPUT_CHANGED", "message": "规划输入已变化或任务已用尽执行额度。"}
            _finish_job(job, slot)
            return None
        now = await database.scalar(select(func.clock_timestamp()))
        _start_job(job, slot, now, owner)
        return JobContext(
            job_id=job.id,
            user_id=user.id,
            kind=job.kind,
            allowed_course_ids=detail.course_ids,
            allowed_material_id=None,
            consent_id=job.consent_id,
            input_revision=detail.input_revision,
            generation=job.generation,
            attempt=job.attempt,
            lease_owner=owner,
            schema_version="1.0",
            budget_micros=PLAN_BUDGET_MICROS,
            spent_micros=job.spent_micros,
            cancel_requested=False,
        )

    @staticmethod
    def _owns_job(job: JobRow | None, ctx: JobContext, now: datetime) -> bool:
        return (
            job is not None
            and job.status == "running"
            and job.lease_owner == ctx.lease_owner
            and job.generation == ctx.generation
            and job.lease_expires_at is not None
            and job.lease_expires_at > now
        )

    async def heartbeat(self, ctx: JobContext) -> bool:
        async with self.sessions.begin() as database:
            slot = await self._slot(database, ctx.job_id)
            job = await database.get(JobRow, ctx.job_id, with_for_update=True)
            now = await database.scalar(select(func.clock_timestamp()))
            if slot is None or not self._owns_job(job, ctx, now):
                return False
            slot.lease_expires_at = job.lease_expires_at = now + _LEASE
            return True

    async def lock_input(
        self, database: AsyncSession, ctx: JobContext
    ) -> tuple[JobRow, MaterialRow, datetime]:
        job = await database.get(JobRow, ctx.job_id, with_for_update=True)
        now = await database.scalar(select(func.clock_timestamp()))
        if not self._owns_job(job, ctx, now):
            raise ContractError("INPUT_CHANGED", "任务租约或执行代次已变化。")
        material = await database.get(MaterialRow, job.material_id)
        if material is None or material.deleted_at is not None or job.cancel_requested:
            raise ContractError("JOB_CANCELLED", "资料已删除或任务已取消。")
        if (
            material.id != ctx.allowed_material_id
            or material.revision != ctx.input_revision
            or job.material_revision != ctx.input_revision
            or material.user_id != ctx.user_id
            or [material.course_id] != ctx.allowed_course_ids
            or job.consent_id != ctx.consent_id
        ):
            raise ContractError("INPUT_CHANGED", "任务的资料、课程或授权已变化。")
        course = await database.get(CourseRow, material.course_id)
        if course is None or course.user_id != ctx.user_id or course.deleted_at is not None:
            raise ContractError("INPUT_CHANGED", "任务的课程已变化。")
        await require_material_consent(
            database, ctx.user_id, material.course_id, job.consent_id, now
        )
        return job, material, now

    async def lock_assessment_input(
        self,
        database: AsyncSession,
        ctx: JobContext,
    ) -> tuple[JobRow, AssessmentJobRow, CourseRow]:
        job = await database.get(JobRow, ctx.job_id, with_for_update=True)
        now = await database.scalar(select(func.clock_timestamp()))
        if not self._owns_job(job, ctx, now) or job.kind != "assessment_generation":
            raise ContractError("INPUT_CHANGED", "出题任务租约或执行代次已变化。")
        detail = await database.get(AssessmentJobRow, ctx.job_id)
        course = await database.get(CourseRow, detail.course_id) if detail is not None else None
        if job.cancel_requested or course is None or course.deleted_at is not None:
            raise ContractError("JOB_CANCELLED", "出题任务已取消或课程已删除。")
        if (
            course.user_id != ctx.user_id
            or [course.id] != ctx.allowed_course_ids
            or course.revision != detail.course_revision
            or ctx.input_revision != course.revision
            or job.consent_id != ctx.consent_id
        ):
            raise ContractError("INPUT_CHANGED", "出题任务的课程、输入或授权已变化。")
        await require_assessment_consent(database, ctx.user_id, course.id, job.consent_id, now)
        return job, detail, course

    async def lock_course_question_input(
        self, database: AsyncSession, ctx: JobContext
    ) -> tuple[JobRow, CourseQuestionRow, CourseRow]:
        job = await database.get(JobRow, ctx.job_id, with_for_update=True)
        now = await database.scalar(select(func.clock_timestamp()))
        if not self._owns_job(job, ctx, now) or job.kind != "course_question":
            raise ContractError("INPUT_CHANGED", "答疑任务租约或执行代次已变化。")
        detail = await database.get(CourseQuestionRow, job.id)
        course = await database.get(CourseRow, detail.course_id) if detail is not None else None
        if job.cancel_requested or course is None or course.deleted_at is not None:
            raise ContractError("JOB_CANCELLED", "答疑任务已取消或课程已删除。")
        if (
            ctx.kind != job.kind
            or course.user_id != ctx.user_id
            or [course.id] != ctx.allowed_course_ids
            or course.revision != detail.course_revision
            or ctx.input_revision != detail.course_revision
            or job.consent_id != ctx.consent_id
        ):
            raise ContractError("INPUT_CHANGED", "答疑任务的课程、输入或授权已变化。")
        await require_course_question_consent(database, ctx.user_id, course.id, job.consent_id, now)
        return job, detail, course

    async def lock_plan_input(
        self,
        database: AsyncSession,
        ctx: JobContext,
    ) -> tuple[JobRow, PlanJobRow, datetime]:
        job = await database.get(JobRow, ctx.job_id, with_for_update=True)
        now = await database.scalar(select(func.clock_timestamp()))
        if (
            not self._owns_job(job, ctx, now)
            or job.kind != ctx.kind
            or job.kind not in PLAN_JOB_KINDS
        ):
            raise ContractError("INPUT_CHANGED", "规划任务租约或执行代次已变化。")
        if job.cancel_requested:
            raise ContractError("JOB_CANCELLED", "规划任务已取消。")
        detail = await database.get(PlanJobRow, job.id)
        user = await database.get(UserRow, ctx.user_id)
        if (
            detail is None
            or user is None
            or detail.user_id != ctx.user_id
            or user.input_revision != ctx.input_revision
            or detail.input_revision != ctx.input_revision
            or detail.course_ids != ctx.allowed_course_ids
            or job.consent_id != ctx.consent_id
        ):
            raise ContractError("INPUT_CHANGED", "规划任务的课程、修订或授权已变化。")
        current = await active_version(database, ctx.user_id)
        if detail.base_version_id != (current.id if current else None):
            raise ContractError("INPUT_CHANGED", "规划任务的当前计划版本已变化。")
        await require_plan_consent(database, ctx.user_id, detail.course_ids, job.consent_id, now)
        return job, detail, now

    async def _tool_scope(self, database: AsyncSession, ctx: JobContext) -> tuple[JobRow, str]:
        if ctx.kind in PLAN_JOB_KINDS:
            raise ContractError("FORBIDDEN", "规划授权仅包含规划摘要数据。")
        if ctx.kind == "assessment_generation":
            job, _, course = await self.lock_assessment_input(database, ctx)
            return job, course.id
        if ctx.kind == "course_question":
            job, _, course = await self.lock_course_question_input(database, ctx)
            return job, course.id
        job, material, _ = await self.lock_input(database, ctx)
        return job, material.course_id

    async def reserve(self, ctx: JobContext, micros: int) -> None:
        async with self.sessions.begin() as database:
            await database.get(UserRow, ctx.user_id, with_for_update=True)
            detail = None
            if ctx.kind == "assessment_generation":
                job, detail, course = await self.lock_assessment_input(database, ctx)
                await checked_scope(database, course, detail)
            elif ctx.kind == "course_question":
                job, question, course = await self.lock_course_question_input(database, ctx)
                evidence_ids = set(
                    await database.scalars(
                        select(JobToolEvidenceRow.chunk_id).where(
                            JobToolEvidenceRow.job_id == job.id,
                            JobToolEvidenceRow.generation == ctx.generation,
                        )
                    )
                )
                if evidence_ids:
                    sources = await database.scalars(
                        course_question_sources(ctx.user_id, course.id, evidence_ids)
                    )
                    if set(sources) != evidence_ids:
                        raise ContractError("INVALID_SOURCE", "用于答疑的资料已失效。")
                question.stage = "generate_answer"
            elif ctx.kind in PLAN_JOB_KINDS:
                job, _, _ = await self.lock_plan_input(database, ctx)
            else:
                job, _, _ = await self.lock_input(database, ctx)
            if job.spent_micros + micros > job_budget(detail, job.kind):
                raise ContractError("BUDGET_EXCEEDED", "超过本次任务预算。")
            job.spent_micros += micros

    async def take_tool_call(self, ctx: JobContext) -> None:
        try:
            async with self.sessions.begin() as database:
                job, _ = await self._tool_scope(database, ctx)
                if job.tool_calls >= MATERIAL_TOOL_LIMIT:
                    raise ContractError("LIMIT_EXCEEDED", "本次任务已达到 30 次只读工具调用上限。")
                job.tool_calls += 1
        except (InterfaceError, OperationalError):
            raise ContractError("SERVICE_UNAVAILABLE", "任务存储暂不可用。", True) from None

    async def search_published_chunks(
        self, ctx: JobContext, course_id: str, vector: list[float], top_k: int
    ) -> SearchResult:
        try:
            async with self.sessions.begin() as database:
                _, allowed_course_id = await self._tool_scope(database, ctx)
                if course_id != allowed_course_id:
                    raise ContractError("FORBIDDEN", "课程超出本次任务的授权范围。")
                score = (1 - MaterialChunkRow.embedding.cosine_distance(vector)).label("score")
                hits = (
                    await database.execute(
                        published_chunk_query(ctx.user_id, course_id)
                        .add_columns(score)
                        .where(score.between(0.65, 1.000001))
                        .order_by(score.desc(), MaterialChunkRow.id)
                        .limit(top_k)
                    )
                ).all()
                if hits:
                    await database.execute(
                        insert(JobToolEvidenceRow)
                        .values(
                            [
                                {
                                    "job_id": ctx.job_id,
                                    "generation": ctx.generation,
                                    "chunk_id": row.id,
                                }
                                for row in hits
                            ]
                        )
                        .on_conflict_do_nothing()
                    )
                items = [
                    SearchChunk(
                        chunk_id=row.id,
                        material_id=row.material_id,
                        page=row.page,
                        text=row.text,
                        score=min(1.0, row.score),
                    )
                    for row in hits
                ]
                return SearchResult(items=items, total=len(items))
        except (InterfaceError, OperationalError):
            raise ContractError("SERVICE_UNAVAILABLE", "资料检索暂不可用。", True) from None

    async def resolve_job_evidence(self, ctx: JobContext, chunk_id: str) -> SourceRef:
        try:
            canonical = str(UUID(chunk_id)) == chunk_id
        except ValueError:
            canonical = False
        if not canonical:
            raise ContractError("NOT_FOUND", "来源不存在。")
        try:
            async with self.sessions.begin() as database:
                _, course_id = await self._tool_scope(database, ctx)
                row = (
                    await database.execute(
                        select(
                            MaterialChunkRow.material_id,
                            MaterialChunkRow.page,
                            MaterialChunkRow.valid,
                            MaterialRow.file_name,
                            MaterialRow.status,
                            MaterialRow.deleted_at,
                        )
                        .select_from(JobToolEvidenceRow)
                        .join(MaterialChunkRow, MaterialChunkRow.id == JobToolEvidenceRow.chunk_id)
                        .join(MaterialRow, MaterialRow.id == MaterialChunkRow.material_id)
                        .where(
                            JobToolEvidenceRow.job_id == ctx.job_id,
                            JobToolEvidenceRow.generation == ctx.generation,
                            JobToolEvidenceRow.chunk_id == chunk_id,
                            MaterialRow.user_id == ctx.user_id,
                            MaterialRow.course_id == course_id,
                        )
                    )
                ).one_or_none()
                if row is None:
                    raise ContractError("NOT_FOUND", "来源不存在。")
                if not row.valid or row.status != "ready" or row.deleted_at is not None:
                    raise ContractError("INVALID_SOURCE", "本次任务的来源已失效。")
                return SourceRef(
                    chunk_id=chunk_id,
                    material_id=row.material_id,
                    file_name=row.file_name,
                    page=row.page,
                    valid=True,
                )
        except (InterfaceError, OperationalError):
            raise ContractError("SERVICE_UNAVAILABLE", "来源查询暂不可用。", True) from None

    async def settle(self, ctx: JobContext, reserved: int, actual: int) -> None:
        async with self.sessions.begin() as database:
            job = await database.get(JobRow, ctx.job_id, with_for_update=True)
            now = await database.scalar(select(func.clock_timestamp()))
            if self._owns_job(job, ctx, now):
                job.spent_micros += actual - reserved

    async def finish_failed(
        self, ctx: JobContext, outcome: WorkflowFailed | WorkflowCancelled
    ) -> None:
        async with self.sessions.begin() as database:
            slot = await self._slot(database, ctx.job_id)
            job = await database.get(JobRow, ctx.job_id, with_for_update=True)
            now = await database.scalar(select(func.clock_timestamp()))
            if slot is None or not self._owns_job(job, ctx, now):
                return
            material = (
                await database.get(MaterialRow, job.material_id, with_for_update=True)
                if job.material_id is not None
                else None
            )
            error = outcome.error
            detail = None
            if job.kind == "assessment_generation":
                detail = await database.get(AssessmentJobRow, job.id)
            course = await database.get(CourseRow, detail.course_id) if detail is not None else None
            deleted = (
                course is None or course.deleted_at is not None
                if job.kind == "assessment_generation"
                else job.kind == "material_processing"
                and (material is None or material.deleted_at is not None)
            )
            job.error = error.model_dump(mode="json")
            if outcome.status == "cancelled" or job.cancel_requested or deleted:
                job.status = "cancelled"
                job.error = {**job_cancelled_error(job.id), "stage": error.stage}
                if job.kind == "course_question":
                    await database.execute(
                        delete(MaterialCheckpointRow).where(MaterialCheckpointRow.job_id == job.id)
                    )
            elif error.retryable and has_retry_capacity(job, detail):
                delay = max(
                    2 if job.attempt == 1 else 5,
                    error.details.get("retry_after_seconds", 0),
                )
                job.status = "pending" if delay <= _MAX_AUTO_RETRY_DELAY else "failed"
                job.available_at = now + timedelta(seconds=delay)
            else:
                job.status = "failed"
            if (
                material is not None
                and material.deleted_at is None
                and material.revision == job.material_revision
            ):
                material.status = "pending" if job.status == "pending" else "failed"
            _finish_job(job, slot)

    async def lock_publication(
        self, database: AsyncSession, ctx: JobContext
    ) -> tuple[JobRow, MaterialRow, AiSlotRow, UserRow]:
        user = await database.get(UserRow, ctx.user_id, with_for_update=True)
        slot = await self._slot(database, ctx.job_id)
        if user is None or slot is None:
            raise ContractError("INPUT_CHANGED", "无法复核发布资格。")
        job, material, _ = await self.lock_input(database, ctx)
        return job, material, slot, user

    def publish_success(self, job: JobRow, slot: AiSlotRow) -> None:
        job.status = "succeeded"
        job.error = None
        _finish_job(job, slot)
