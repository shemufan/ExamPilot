import json
from uuid import uuid4

from sqlalchemy import func, select
from sqlalchemy.exc import InterfaceError, OperationalError
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.application.errors import ContractError
from app.application.schemas.api.generated import Course, CourseCreateRequest
from app.infrastructure.db.models.course import CourseRow
from app.infrastructure.db.models.idempotency import IdempotencyRow
from app.infrastructure.db.repositories.account_sessions import (
    check_csrf,
    lock_account_for_session,
    lock_active_session,
    refresh_idle_expiration,
)

COURSE_LIMIT = 10


class PostgresCourseRepository:
    def __init__(self, sessions: async_sessionmaker) -> None:
        self.sessions = sessions

    async def list_courses(self, token_hash: bytes) -> list[Course]:
        try:
            async with self.sessions.begin() as database:
                current_session, now = await lock_active_session(database, token_hash)
                rows = await database.scalars(
                    select(CourseRow)
                    .where(
                        CourseRow.user_id == current_session.user_id, CourseRow.deleted_at.is_(None)
                    )
                    .order_by(CourseRow.exam_at.asc().nulls_last(), CourseRow.id.asc())
                )
                refresh_idle_expiration(current_session, now)
                return [Course.model_validate(row, from_attributes=True) for row in rows]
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
