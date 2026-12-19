from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from hashlib import sha256
from json import dumps

from pydantic import TypeAdapter
from sqlalchemy import Row, Select, and_, delete, false, func, or_, select, true
from sqlalchemy.exc import InterfaceError, OperationalError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.application.errors import ContractError
from app.application.ports.jobs import JobCommand, JobQuery
from app.application.schemas.api.generated import (
    AssessmentGenerationSucceededJob,
    AssessmentJobResult,
    CancelledJob,
    CourseQuestionSucceededJob,
    FailedJob,
    Job,
    JobExecutionError,
    JobList,
    JobReceipt,
    MaterialJobResult,
    MaterialProcessingSucceededJob,
    PendingJob,
    PlanDraftJobResult,
    PlanGenerationSucceededJob,
    QuestionJobResult,
    ReplanSucceededJob,
)
from app.domain.contract_types import JobStage
from app.infrastructure.db.models.assessment import AssessmentJobRow, AssessmentRow
from app.infrastructure.db.models.course import CourseRow
from app.infrastructure.db.models.course_question import CourseQuestionRow
from app.infrastructure.db.models.idempotency import IdempotencyRow
from app.infrastructure.db.models.job import JobRow
from app.infrastructure.db.models.material import MaterialRow
from app.infrastructure.db.models.material_result import MaterialCheckpointRow
from app.infrastructure.db.models.model_consent import ModelConsentRow
from app.infrastructure.db.models.plan import PlanDraftRow, PlanJobRow
from app.infrastructure.db.models.user import UserRow
from app.infrastructure.db.repositories.account_sessions import (
    check_csrf,
    lock_account_for_session,
    lock_active_session,
    refresh_idle_expiration,
)
from app.infrastructure.db.repositories.assessment_processing import (
    checked_scope,
    require_assessment_consent,
)
from app.infrastructure.db.repositories.course_questions import require_course_question_consent
from app.infrastructure.db.repositories.material_jobs import (
    has_retry_capacity,
    job_cancelled_error,
)
from app.infrastructure.db.repositories.materials import _canonical_uuid, require_material_consent
from app.infrastructure.db.repositories.plan_data import active_version, require_plan_consent

_JOB = TypeAdapter(Job)
_RECEIPT = TypeAdapter(JobReceipt)
_STAGE = TypeAdapter(JobStage)
type JobDetailRow = Row[
    tuple[
        JobRow,
        MaterialRow | None,
        AssessmentJobRow | None,
        CourseRow | None,
        AssessmentRow | None,
        PlanJobRow | None,
        str | None,
        int | None,
        JobStage | None,
        PlanDraftRow | None,
        ModelConsentRow,
        datetime | None,
        bool | None,
        bool | None,
        int | None,
    ]
]


def _owned_jobs(user_id: str) -> Select:
    return (
        select(
            JobRow,
            MaterialRow,
            AssessmentJobRow,
            CourseRow,
            AssessmentRow,
            PlanJobRow,
            CourseQuestionRow.id,
            CourseQuestionRow.course_revision,
            CourseQuestionRow.stage,
        )
        .select_from(JobRow)
        .outerjoin(MaterialRow, MaterialRow.id == JobRow.material_id)
        .outerjoin(AssessmentJobRow, AssessmentJobRow.job_id == JobRow.id)
        .outerjoin(CourseQuestionRow, CourseQuestionRow.job_id == JobRow.id)
        .outerjoin(
            CourseRow,
            CourseRow.id
            == func.coalesce(
                MaterialRow.course_id, AssessmentJobRow.course_id, CourseQuestionRow.course_id
            ),
        )
        .outerjoin(AssessmentRow, AssessmentRow.job_id == JobRow.id)
        .outerjoin(PlanJobRow, PlanJobRow.job_id == JobRow.id)
        .where(
            or_(
                PlanJobRow.user_id == user_id,
                and_(
                    CourseRow.user_id == user_id,
                    MaterialRow.deleted_at.is_(None),
                    CourseRow.deleted_at.is_(None),
                    (MaterialRow.id.is_(None) | (MaterialRow.user_id == user_id)),
                ),
            ),
        )
    )


def _select_details(query: Select):
    progress = (
        select(
            func.max(MaterialCheckpointRow.completed_at).label("completed_at"),
            func.bool_or(MaterialCheckpointRow.stage == "parse_pages").label("parsed"),
            func.bool_or(MaterialCheckpointRow.stage == "chunk_embed").label("embedded"),
        )
        .where(
            MaterialCheckpointRow.job_id == JobRow.id,
            MaterialCheckpointRow.completed_at.is_not(None),
        )
        .correlate(JobRow)
        .lateral()
    )
    return (
        query.join(ModelConsentRow, ModelConsentRow.id == JobRow.consent_id)
        .outerjoin(PlanDraftRow, PlanDraftRow.job_id == JobRow.id)
        .outerjoin(progress, true())
        .add_columns(
            PlanDraftRow,
            ModelConsentRow,
            progress.c.completed_at,
            progress.c.parsed,
            progress.c.embedded,
            select(UserRow.input_revision)
            .where(UserRow.id == PlanJobRow.user_id)
            .scalar_subquery(),
        )
    )


def _retryable_failure(job: JobRow, assessment: AssessmentJobRow | None = None) -> bool:
    return (
        job.status == "failed"
        and job.error is not None
        and job.error.get("retryable") is True
        and has_retry_capacity(job, assessment)
    )


def _terminal_error(job: JobRow, material_stage: JobStage) -> tuple[JobExecutionError, JobStage]:
    payload = job.error or {}
    stage = payload.get("stage")
    if stage is not None:
        material_stage = _STAGE.validate_python(stage)
    if job.status == "cancelled":
        payload = job_cancelled_error(payload.get("requestId", job.id))
    return (
        JobExecutionError.model_validate(
            {
                "details": {},
                "retryable": False,
                "requestId": job.id,
                **payload,
            }
        ),
        material_stage,
    )


def _to_job(row: JobDetailRow, now: datetime) -> Job:
    (
        job,
        material,
        assessment,
        course,
        published,
        plan,
        question_id,
        question_revision,
        question_stage,
        draft,
        consent,
        checkpoint_time,
        parsed,
        embedded,
        input_revision,
    ) = row
    known_update = max(job.updated_at, checkpoint_time or job.created_at)
    stage: JobStage = "validate"
    if question_stage is not None:
        stage = "load_scope" if job.status == "pending" else question_stage
    elif assessment is not None:
        stage = "generate_questions" if checkpoint_time is not None else "load_scope"
    elif plan is not None:
        if job.status == "pending":
            stage = "load_snapshot"
        elif checkpoint_time is None:
            stage = "generate_tasks"
        else:
            stage = "schedule"
    elif embedded:
        stage = "extract_knowledge"
    elif parsed:
        stage = "chunk_embed"
    elif job.status == "running":
        stage = "parse_pages"

    fields = {
        "job_id": job.id,
        "kind": job.kind,
        "attempt": max(1, job.attempt),
        "resource_id": material.id
        if material is not None
        else published.id
        if published is not None
        else draft.id
        if draft is not None
        else question_id
        if job.status == "succeeded"
        else None,
        "course_ids": plan.course_ids if plan is not None else [course.id],
        "created_at": job.created_at.astimezone(UTC).replace(microsecond=0),
        "updated_at": known_update.astimezone(UTC).replace(microsecond=0),
        "cancel_requested": job.cancel_requested,
    }
    if job.status == "succeeded":
        if question_id is not None:
            return CourseQuestionSucceededJob(
                **fields,
                status="succeeded",
                stage="publish",
                result=QuestionJobResult(type="course_question", question_id=question_id),
                error=None,
                can_retry=False,
            )
        if plan is not None:
            response_type = (
                PlanGenerationSucceededJob if job.kind == "plan_generation" else ReplanSucceededJob
            )
            return response_type(
                **fields,
                status="succeeded",
                stage="save_draft",
                result=PlanDraftJobResult(type="plan_draft", draft_id=draft.id, revision=1),
                error=None,
                can_retry=False,
            )
        if assessment is not None:
            return AssessmentGenerationSucceededJob(
                **fields,
                status="succeeded",
                stage="publish",
                result=AssessmentJobResult(type="assessment", assessment_id=published.id),
                error=None,
                can_retry=False,
            )
        return MaterialProcessingSucceededJob(
            **fields,
            status="succeeded",
            stage="publish",
            result=MaterialJobResult(
                type="material", material_id=material.id, unparsed_pages=material.unparsed_pages
            ),
            error=None,
            can_retry=False,
        )
    if job.status in {"pending", "running"}:
        return PendingJob(
            **fields, status=job.status, stage=stage, result=None, error=None, can_retry=False
        )

    error, stage = _terminal_error(job, stage)
    if job.status == "cancelled":
        return CancelledJob(
            **fields, status="cancelled", stage=stage, result=None, error=error, can_retry=False
        )
    return FailedJob(
        **fields,
        status="failed",
        stage=stage,
        result=None,
        error=error,
        can_retry=(
            _retryable_failure(job, assessment)
            and (
                plan.input_revision == input_revision
                if plan is not None
                else assessment.course_revision == course.revision
                if assessment is not None
                else question_revision == course.revision
                if question_revision is not None
                else material.revision == job.material_revision
            )
            and consent.revoked_at is None
            and consent.expires_at > now
        ),
    )


def _ordered_details(query: Select) -> Select:
    return _select_details(query).order_by(JobRow.created_at.desc(), JobRow.id)


async def active_jobs(database: AsyncSession, user_id: str, now: datetime) -> list[Job]:
    rows = await database.execute(
        _ordered_details(_owned_jobs(user_id).where(JobRow.status.in_(("pending", "running"))))
    )
    return [_to_job(row, now) for row in rows]


class PostgresJobs:
    def __init__(self, sessions: async_sessionmaker) -> None:
        self.sessions = sessions

    async def get(self, token_hash: bytes, job_id: str) -> Job:
        try:
            async with self.sessions.begin() as database:
                session, now = await lock_active_session(database, token_hash)
                job = await self._get(database, session.user_id, job_id, now)
                refresh_idle_expiration(session, now)
                return job
        except (InterfaceError, OperationalError):
            raise ContractError("SERVICE_UNAVAILABLE", "数据库暂不可用。", True) from None

    async def list(self, token_hash: bytes, query: JobQuery) -> JobList:
        try:
            async with self.sessions.begin() as database:
                session, now = await lock_active_session(database, token_hash)
                filtered = _owned_jobs(session.user_id)
                if query.status is not None:
                    filtered = filtered.where(JobRow.status == query.status)
                if query.kind is not None:
                    filtered = filtered.where(JobRow.kind == query.kind)
                if query.course_id is not None:
                    filtered = filtered.where(
                        or_(
                            CourseRow.id == query.course_id,
                            PlanJobRow.course_ids.contains([query.course_id]),
                        )
                        if _canonical_uuid(query.course_id)
                        else false()
                    )

                matches = filtered.with_only_columns(JobRow.id).subquery()
                total = await database.scalar(select(func.count()).select_from(matches))
                page = await database.execute(
                    _ordered_details(filtered)
                    .offset(min(query.offset, 2**63 - 1))
                    .limit(query.limit)
                )
                refresh_idle_expiration(session, now)
                return JobList(items=[_to_job(row, now) for row in page], total=total or 0)
        except (InterfaceError, OperationalError):
            raise ContractError("SERVICE_UNAVAILABLE", "数据库暂不可用。", True) from None

    async def _get(self, database: AsyncSession, user_id: str, job_id: str, now: datetime) -> Job:
        if _canonical_uuid(job_id):
            row = (
                await database.execute(
                    _select_details(_owned_jobs(user_id).where(JobRow.id == job_id))
                )
            ).one_or_none()
            if row is not None:
                return _to_job(row, now)
        raise ContractError("NOT_FOUND", "任务不存在。")

    async def cancel(self, command: JobCommand) -> Job:
        return await self._write(command, "cancel", 200, _JOB, self._cancel)

    async def retry(self, command: JobCommand) -> JobReceipt:
        return await self._write(command, "retry", 202, _RECEIPT, self._retry)

    async def _write[Result](
        self,
        command: JobCommand,
        action: str,
        status_code: int,
        adapter: TypeAdapter[Result],
        apply: Callable[
            [
                AsyncSession,
                JobRow,
                MaterialRow | None,
                AssessmentJobRow | None,
                CourseRow | None,
                PlanJobRow | None,
                int | None,
                UserRow,
                datetime,
                JobCommand,
            ],
            Awaitable[Result],
        ],
    ) -> Result:
        try:
            async with self.sessions.begin() as database:
                user = await lock_account_for_session(database, command.token_hash)
                session, now = await lock_active_session(database, command.token_hash)
                check_csrf(session, command.csrf)
                if not _canonical_uuid(command.job_id):
                    raise ContractError("NOT_FOUND", "任务不存在。")
                row = (
                    await database.execute(
                        _owned_jobs(user.id)
                        .where(JobRow.id == command.job_id)
                        .with_for_update(of=JobRow)
                    )
                ).one_or_none()
                if row is None:
                    raise ContractError("NOT_FOUND", "任务不存在。")
                job, material, assessment, course, _, plan, _, question_revision, _ = row

                path = f"/api/jobs/{job.id}/{action}"
                fingerprint = sha256(command.idempotency_key.encode()).digest()
                previous = await database.get(
                    IdempotencyRow, (user.id, "POST", path, command.idempotency_key)
                )
                refresh_idle_expiration(session, now)
                if previous is not None:
                    if previous.request_hash != fingerprint:
                        raise ContractError("IDEMPOTENCY_CONFLICT", "该幂等键已用于其他请求。")
                    return adapter.validate_json(dumps(previous.response_body))

                result = await apply(
                    database,
                    job,
                    material,
                    assessment,
                    course,
                    plan,
                    question_revision,
                    user,
                    now,
                    command,
                )
                database.add(
                    IdempotencyRow(
                        user_id=user.id,
                        method="POST",
                        path=path,
                        key=command.idempotency_key,
                        request_hash=fingerprint,
                        status_code=status_code,
                        response_body=adapter.dump_python(result, mode="json"),
                    )
                )
                return result
        except (InterfaceError, OperationalError):
            raise ContractError("SERVICE_UNAVAILABLE", "数据库暂不可用。", True) from None

    async def _cancel(
        self,
        database: AsyncSession,
        job: JobRow,
        material: MaterialRow | None,
        _assessment: AssessmentJobRow | None,
        _course: CourseRow | None,
        _plan: PlanJobRow | None,
        question_revision: int | None,
        user: UserRow,
        now: datetime,
        command: JobCommand,
    ) -> Job:
        if job.status in {"failed", "succeeded"}:
            raise ContractError("JOB_ALREADY_FINISHED", "任务已结束。")
        if job.status == "pending":
            job.cancel_requested = True
            job.status = "cancelled"
            job.error = job_cancelled_error(command.request_id)
            if question_revision is not None:
                await database.execute(
                    delete(MaterialCheckpointRow).where(MaterialCheckpointRow.job_id == job.id)
                )
            if material is not None and job.material_revision == material.revision:
                material.status = "failed"
        elif job.status == "running":
            job.cancel_requested = True
        await database.flush()
        await database.refresh(job, ["updated_at"])
        return await self._get(database, user.id, job.id, now)

    @staticmethod
    async def _retry(
        database: AsyncSession,
        job: JobRow,
        material: MaterialRow | None,
        assessment: AssessmentJobRow | None,
        course: CourseRow | None,
        plan: PlanJobRow | None,
        question_revision: int | None,
        user: UserRow,
        now: datetime,
        _command: JobCommand,
    ) -> JobReceipt:
        if not _retryable_failure(job, assessment):
            raise ContractError("INVALID_STATE", "当前任务无法重试。")
        if plan is not None:
            expected, current = plan.input_revision, user.input_revision
        elif question_revision is not None:
            expected, current = question_revision, course.revision
        else:
            expected = (
                assessment.course_revision if assessment is not None else job.material_revision
            )
            current = course.revision if assessment is not None else material.revision
        if expected != current:
            raise ContractError(
                "VERSION_CONFLICT",
                "任务对应的输入版本已变化。",
                details={
                    "expectedRevision": expected,
                    "currentRevision": current,
                },
            )
        if plan is not None:
            active = await active_version(database, user.id)
            if plan.base_version_id != (active.id if active else None):
                raise ContractError("VERSION_CONFLICT", "任务对应的计划版本已变化。")
            await require_plan_consent(database, user.id, plan.course_ids, job.consent_id, now)
        elif assessment is not None:
            await require_assessment_consent(
                database, course.user_id, course.id, job.consent_id, now
            )
            try:
                await checked_scope(database, course, assessment)
            except ContractError as error:
                if error.code != "INPUT_CHANGED":
                    raise
                raise ContractError("VERSION_CONFLICT", "出题范围或来源已变化。") from error
        elif question_revision is not None:
            await require_course_question_consent(database, user.id, course.id, job.consent_id, now)
        else:
            await require_material_consent(database, course.user_id, course.id, job.consent_id, now)
        job.status = "pending"
        job.available_at = max(now, job.available_at)
        job.error = None
        job.cancel_requested = False
        if material is not None:
            material.status = "processing"
        return JobReceipt(
            job_id=job.id,
            status="pending",
            resource_id=material.id if material is not None else None,
        )
