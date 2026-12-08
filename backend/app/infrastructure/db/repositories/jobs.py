from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from hashlib import sha256
from json import dumps

from pydantic import TypeAdapter
from sqlalchemy import Row, Select, false, func, select, true
from sqlalchemy.exc import InterfaceError, OperationalError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.application.errors import ContractError
from app.application.ports.jobs import JobCommand, JobQuery
from app.application.schemas.api.generated import (
    CancelledJob,
    FailedJob,
    Job,
    JobExecutionError,
    JobList,
    JobReceipt,
    MaterialJobResult,
    MaterialProcessingSucceededJob,
    PendingJob,
)
from app.domain.contract_types import JobStage
from app.infrastructure.db.models.course import CourseRow
from app.infrastructure.db.models.idempotency import IdempotencyRow
from app.infrastructure.db.models.job import JobRow
from app.infrastructure.db.models.material import MaterialRow
from app.infrastructure.db.models.material_result import MaterialCheckpointRow
from app.infrastructure.db.models.model_consent import ModelConsentRow
from app.infrastructure.db.repositories.account_sessions import (
    check_csrf,
    lock_account_for_session,
    lock_active_session,
    refresh_idle_expiration,
)
from app.infrastructure.db.repositories.material_jobs import (
    has_retry_capacity,
    job_cancelled_error,
)
from app.infrastructure.db.repositories.materials import _canonical_uuid, require_material_consent

_JOB = TypeAdapter(Job)
_RECEIPT = TypeAdapter(JobReceipt)
_STAGE = TypeAdapter(JobStage)
_MATERIAL_KIND = "material_processing"

type JobDetailRow = Row[
    tuple[JobRow, MaterialRow, ModelConsentRow, datetime | None, bool | None, bool | None]
]


def _owned_jobs(user_id: str) -> Select[tuple[JobRow, MaterialRow]]:
    return (
        select(JobRow, MaterialRow)
        .join(MaterialRow, MaterialRow.id == JobRow.material_id)
        .join(CourseRow, CourseRow.id == MaterialRow.course_id)
        .where(
            MaterialRow.user_id == user_id,
            CourseRow.user_id == user_id,
            MaterialRow.deleted_at.is_(None),
            CourseRow.deleted_at.is_(None),
        )
    )


def _select_details(query: Select[tuple[JobRow, MaterialRow]]):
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
        .outerjoin(progress, true())
        .add_columns(
            ModelConsentRow, progress.c.completed_at, progress.c.parsed, progress.c.embedded
        )
    )


def _retryable_failure(job: JobRow) -> bool:
    return (
        job.status == "failed"
        and job.error is not None
        and job.error.get("retryable") is True
        and has_retry_capacity(job)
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
    job, material, consent, checkpoint_time, parsed, embedded = row
    known_update = max(job.updated_at, checkpoint_time or job.created_at)
    stage: JobStage = "validate"
    if embedded:
        stage = "extract_knowledge"
    elif parsed:
        stage = "chunk_embed"
    elif job.status == "running":
        stage = "parse_pages"

    fields = {
        "job_id": job.id,
        "kind": _MATERIAL_KIND,
        "attempt": max(1, job.attempt),
        "resource_id": material.id,
        "course_ids": [material.course_id],
        "created_at": job.created_at.astimezone(UTC).replace(microsecond=0),
        "updated_at": known_update.astimezone(UTC).replace(microsecond=0),
        "cancel_requested": job.cancel_requested,
    }
    if job.status == "succeeded":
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
            _retryable_failure(job)
            and material.revision == job.material_revision
            and consent.revoked_at is None
            and consent.expires_at > now
        ),
    )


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
                if query.kind is not None and query.kind != _MATERIAL_KIND:
                    filtered = filtered.where(false())
                if query.course_id is not None:
                    filtered = filtered.where(
                        MaterialRow.course_id == query.course_id
                        if _canonical_uuid(query.course_id)
                        else false()
                    )

                matches = filtered.with_only_columns(JobRow.id).subquery()
                total = await database.scalar(select(func.count()).select_from(matches))
                page = await database.execute(
                    _select_details(filtered)
                    .order_by(JobRow.created_at.desc(), JobRow.id)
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
            [AsyncSession, JobRow, MaterialRow, datetime, JobCommand], Awaitable[Result]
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
                job, material = row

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

                result = await apply(database, job, material, now, command)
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
        material: MaterialRow,
        now: datetime,
        command: JobCommand,
    ) -> Job:
        if job.status in {"failed", "succeeded"}:
            raise ContractError("JOB_ALREADY_FINISHED", "任务已结束。")
        if job.status == "pending":
            job.cancel_requested = True
            job.status = "cancelled"
            job.error = job_cancelled_error(command.request_id)
            if job.material_revision == material.revision:
                material.status = "failed"
        elif job.status == "running":
            job.cancel_requested = True
        await database.flush()
        await database.refresh(job, ["updated_at"])
        return await self._get(database, material.user_id, job.id, now)

    @staticmethod
    async def _retry(
        database: AsyncSession,
        job: JobRow,
        material: MaterialRow,
        now: datetime,
        _command: JobCommand,
    ) -> JobReceipt:
        if not _retryable_failure(job):
            raise ContractError("INVALID_STATE", "当前任务无法重试。")
        if job.material_revision != material.revision:
            raise ContractError(
                "VERSION_CONFLICT",
                "任务对应的资料版本已变化。",
                details={
                    "expectedRevision": job.material_revision,
                    "currentRevision": material.revision,
                },
            )
        await require_material_consent(
            database, material.user_id, material.course_id, job.consent_id, now
        )
        job.status = "pending"
        job.available_at = max(now, job.available_at)
        job.error = None
        job.cancel_requested = False
        material.status = "processing"
        return JobReceipt(job_id=job.id, status="pending", resource_id=material.id)
