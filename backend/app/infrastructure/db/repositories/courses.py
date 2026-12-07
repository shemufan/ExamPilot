import json
from uuid import UUID, uuid4

from sqlalchemy import Select, func, select
from sqlalchemy.exc import InterfaceError, OperationalError
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.application.errors import ContractError
from app.application.ports.courses import CourseDeletePreviewSnapshot
from app.application.schemas.api.generated import Course, CourseCreateRequest, CoursePatchRequest
from app.domain.delete_previews import DeleteImpact
from app.infrastructure.db.models.course import CourseRow
from app.infrastructure.db.models.idempotency import IdempotencyRow
from app.infrastructure.db.repositories.account_sessions import (
    check_csrf,
    lock_account_for_session,
    lock_active_session,
    refresh_idle_expiration,
)

COURSE_LIMIT = 10


def _active_courses_for_user(user_id: str) -> Select[tuple[CourseRow]]:
    return select(CourseRow).where(CourseRow.user_id == user_id, CourseRow.deleted_at.is_(None))


def _active_course_for_user(user_id: str, course_id: str) -> Select[tuple[CourseRow]] | None:
    try:
        canonical_id = str(UUID(course_id))
    except ValueError:
        return None
    if canonical_id != course_id:
        return None
    return _active_courses_for_user(user_id).where(CourseRow.id == course_id)


class PostgresCourseRepository:
    def __init__(self, sessions: async_sessionmaker) -> None:
        self.sessions = sessions

    async def list_courses(self, token_hash: bytes) -> list[Course]:
        try:
            async with self.sessions.begin() as database:
                current_session, now = await lock_active_session(database, token_hash)
                rows = await database.scalars(
                    _active_courses_for_user(current_session.user_id).order_by(
                        CourseRow.exam_at.asc().nulls_last(), CourseRow.id.asc()
                    )
                )
                refresh_idle_expiration(current_session, now)
                return [Course.model_validate(row, from_attributes=True) for row in rows]
        except (InterfaceError, OperationalError):
            raise ContractError("SERVICE_UNAVAILABLE", "数据库暂不可用。", True) from None

    async def get_course(self, token_hash: bytes, course_id: str) -> Course | None:
        row = await self._read_course(token_hash, course_id)
        return Course.model_validate(row, from_attributes=True) if row is not None else None

    async def get_delete_preview(
        self, token_hash: bytes, course_id: str
    ) -> CourseDeletePreviewSnapshot | None:
        row = await self._read_course(token_hash, course_id)
        if row is None:
            return None
        # Linked materials, assessments and plan tasks do not have persistence yet.
        return CourseDeletePreviewSnapshot(row.user_id, row.id, row.revision, DeleteImpact())

    async def _read_course(self, token_hash: bytes, course_id: str) -> CourseRow | None:
        try:
            async with self.sessions.begin() as database:
                current_session, now = await lock_active_session(database, token_hash)
                query = _active_course_for_user(current_session.user_id, course_id)
                if query is None:
                    return None

                row = await database.scalar(query)
                if row is None:
                    return None
                refresh_idle_expiration(current_session, now)
                return row
        except (InterfaceError, OperationalError):
            raise ContractError("SERVICE_UNAVAILABLE", "数据库暂不可用。", True) from None

    async def update_course(
        self,
        token_hash: bytes,
        csrf_token: str | None,
        course_id: str,
        payload: CoursePatchRequest,
    ) -> tuple[Course, int]:
        fields = payload.model_dump(
            include={"name", "description", "exam_at", "priority"},
            exclude_unset=True,
            by_alias=False,
        )
        try:
            async with self.sessions.begin() as database:
                user = await lock_account_for_session(database, token_hash)
                current_session, now = await lock_active_session(database, token_hash)
                check_csrf(current_session, csrf_token)

                query = _active_course_for_user(user.id, course_id)
                row = await database.scalar(query.with_for_update()) if query is not None else None
                if row is None:
                    raise ContractError("NOT_FOUND", "课程不存在。")
                if row.revision != payload.revision:
                    raise ContractError(
                        "VERSION_CONFLICT",
                        "课程已更新，请刷新后重试。",
                        details={
                            "expectedRevision": payload.revision,
                            "currentRevision": row.revision,
                        },
                    )
                if "included_knowledge_point_ids" in payload.model_fields_set:
                    raise ContractError(
                        "SERVICE_UNAVAILABLE",
                        "复习范围编辑尚未接入。",
                        details={"field": "includedKnowledgePointIds"},
                    )

                changes = {
                    field: value for field, value in fields.items() if value != getattr(row, field)
                }
                for field, value in changes.items():
                    setattr(row, field, value)
                if changes:
                    row.revision += 1
                if changes.keys() & {"exam_at", "priority"}:
                    user.input_revision += 1
                refresh_idle_expiration(current_session, now)
                return Course.model_validate(row, from_attributes=True), user.input_revision
        except (InterfaceError, OperationalError):
            raise ContractError("SERVICE_UNAVAILABLE", "数据库暂不可用。", True) from None

    async def create_course(
        self,
        token_hash: bytes,
        csrf_token: str | None,
        payload: CourseCreateRequest,
        request_hash: bytes,
    ) -> Course:
        try:
            async with self.sessions.begin() as database:
                # Serialize planning input changes across all sessions of this account.
                user = await lock_account_for_session(database, token_hash)
                current_session, now = await lock_active_session(database, token_hash)
                check_csrf(current_session, csrf_token)
                refresh_idle_expiration(current_session, now)

                method, path = "POST", "/api/courses"
                previous = await database.get(
                    IdempotencyRow, (user.id, method, path, payload.idempotency_key)
                )
                if previous is not None:
                    if previous.request_hash != request_hash:
                        raise ContractError(
                            "IDEMPOTENCY_CONFLICT", "该幂等键已用于不同的课程请求。"
                        )
                    return Course.model_validate_json(json.dumps(previous.response_body))

                count = (
                    await database.execute(
                        select(func.count())
                        .select_from(CourseRow)
                        .where(CourseRow.user_id == user.id, CourseRow.deleted_at.is_(None))
                    )
                ).scalar_one()
                if count >= COURSE_LIMIT:
                    raise ContractError(
                        "LIMIT_EXCEEDED",
                        "每个账号最多创建 10 门课程。",
                        details={"limit": COURSE_LIMIT, "actual": count + 1},
                    )

                row = CourseRow(
                    id=str(uuid4()),
                    user_id=user.id,
                    name=payload.name,
                    description=payload.description,
                    exam_at=payload.exam_at,
                    priority=payload.priority,
                )
                database.add(row)
                user.input_revision += 1
                await database.flush()
                course = Course.model_validate(row, from_attributes=True)
                database.add(
                    IdempotencyRow(
                        user_id=user.id,
                        method=method,
                        path=path,
                        key=payload.idempotency_key,
                        request_hash=request_hash,
                        status_code=201,
                        response_body=course.model_dump(mode="json"),
                    )
                )
                return course
        except (InterfaceError, OperationalError):
            raise ContractError("SERVICE_UNAVAILABLE", "数据库暂不可用。", True) from None
