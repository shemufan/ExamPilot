from datetime import UTC, datetime
from json import dumps
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.exc import InterfaceError, OperationalError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.application.errors import ContractError
from app.application.schemas.api.generated import CourseQuestion, CourseQuestionRequest, JobReceipt
from app.infrastructure.db.models.course import CourseRow
from app.infrastructure.db.models.course_question import CourseQuestionRow
from app.infrastructure.db.models.job import JobRow
from app.infrastructure.db.models.material import MaterialRow
from app.infrastructure.db.models.material_result import MaterialChunkRow
from app.infrastructure.db.models.model_consent import ModelConsentRow
from app.infrastructure.db.repositories.account_sessions import (
    check_csrf,
    lock_account_for_session,
    lock_active_session,
    refresh_idle_expiration,
)
from app.infrastructure.db.repositories.assessments import (
    _course,
    _fingerprint,
    _replay,
    _save_replay,
)
from app.infrastructure.db.repositories.materials import _canonical_uuid, published_chunk_query


async def require_course_question_consent(
    database: AsyncSession,
    user_id: str,
    course_id: str,
    consent_id: str,
    now: datetime,
) -> None:
    consent = (
        await database.get(ModelConsentRow, consent_id) if _canonical_uuid(consent_id) else None
    )
    details = {"purpose": "course_question", "courseIds": [course_id]}
    if (
        consent is None
        or consent.user_id != user_id
        or consent.course_ids != [course_id]
        or consent.purpose != "course_question"
        or set(consent.data_categories) != {"course_text", "source_metadata", "user_question"}
    ):
        raise ContractError("MODEL_CONSENT_REQUIRED", "请先授权此课程的答疑。", details=details)
    if consent.revoked_at is not None:
        raise ContractError("MODEL_CONSENT_REVOKED", "答疑授权已撤销。", details=details)
    if consent.expires_at <= now:
        raise ContractError("MODEL_CONSENT_REQUIRED", "答疑授权已过期。", details=details)


def course_question_sources(user_id: str, course_id: str, chunk_ids: set[str]):
    return (
        published_chunk_query(user_id, course_id)
        .with_only_columns(
            MaterialChunkRow.id,
            MaterialChunkRow.material_id,
            MaterialChunkRow.page,
            MaterialRow.file_name,
        )
        .where(MaterialChunkRow.id.in_(chunk_ids))
    )


class PostgresCourseQuestions:
    def __init__(self, sessions: async_sessionmaker) -> None:
        self.sessions = sessions

    async def create(
        self, token_hash: bytes, csrf: str | None, course_id: str, payload: CourseQuestionRequest
    ) -> JobReceipt:
        path = f"/api/courses/{course_id}/questions"
        key = payload.idempotency_key
        fingerprint = _fingerprint(payload.model_dump(mode="json", exclude={"idempotency_key"}))
        try:
            async with self.sessions.begin() as database:
                user = await lock_account_for_session(database, token_hash)
                session, now = await lock_active_session(database, token_hash)
                check_csrf(session, csrf)
                course = await _course(database, user.id, course_id)
                refresh_idle_expiration(session, now)
                previous = await _replay(
                    database, user.id, "POST", path, key, fingerprint, JobReceipt
                )
                if previous is not None:
                    return previous
                await require_course_question_consent(
                    database, user.id, course.id, payload.consent_id, now
                )
                job_id = str(uuid4())
                database.add(
                    JobRow(
                        id=job_id,
                        kind="course_question",
                        consent_id=payload.consent_id,
                        status="pending",
                        attempt=0,
                        generation=0,
                        created_at=now,
                        available_at=now,
                    )
                )
                await database.flush()
                database.add(
                    CourseQuestionRow(
                        job_id=job_id,
                        id=str(uuid4()),
                        course_id=course.id,
                        course_revision=course.revision,
                        question=payload.question,
                    )
                )
                receipt = JobReceipt(job_id=job_id, status="pending", resource_id=None)
                return await _save_replay(
                    database, user.id, "POST", path, key, fingerprint, receipt, 202
                )
        except (InterfaceError, OperationalError):
            raise ContractError("SERVICE_UNAVAILABLE", "数据库暂不可用。", True) from None

    async def get(self, token_hash: bytes, question_id: str) -> CourseQuestion:
        try:
            async with self.sessions.begin() as database:
                session, now = await lock_active_session(database, token_hash)
                row = None
                if _canonical_uuid(question_id):
                    row = await database.scalar(
                        select(CourseQuestionRow)
                        .join(CourseRow, CourseRow.id == CourseQuestionRow.course_id)
                        .where(
                            CourseQuestionRow.id == question_id,
                            CourseQuestionRow.published_at.is_not(None),
                            CourseRow.user_id == session.user_id,
                            CourseRow.deleted_at.is_(None),
                        )
                    )
                if row is None:
                    raise ContractError("NOT_FOUND", "问答记录不存在。")

                answer = CourseQuestion.model_validate_json(
                    dumps(
                        {
                            **row.answer,
                            "id": row.id,
                            "courseId": row.course_id,
                            "question": row.question,
                            "createdAt": row.published_at.astimezone(UTC).isoformat(),
                        }
                    )
                )
                sources = [source for part in answer.answer_parts for source in part.sources]
                if sources:
                    active = await database.execute(
                        course_question_sources(
                            session.user_id, row.course_id, {source.chunk_id for source in sources}
                        )
                    )
                    valid_ids = {source.id for source in active}
                    for source in sources:
                        source.valid = source.chunk_id in valid_ids
                refresh_idle_expiration(session, now)
                return answer
        except (InterfaceError, OperationalError):
            raise ContractError("SERVICE_UNAVAILABLE", "数据库暂不可用。", True) from None
