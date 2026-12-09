import json
from dataclasses import replace
from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import Select, delete, func, select, update
from sqlalchemy.exc import InterfaceError, OperationalError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.application.errors import ContractError
from app.application.ports.courses import CourseDeletePreviewSnapshot
from app.application.schemas.api.generated import (
    Course,
    CourseCreateRequest,
    CourseMutationResponse,
    CoursePatchRequest,
    DeleteResponse,
    DiagnosticDecisionRequest,
    DiagnosticDecisionResponse,
    PlanImpact,
)
from app.domain.delete_previews import DeletePreviewSigner
from app.infrastructure.db.models.assessment import (
    AssessmentJobRow,
    AssessmentRow,
    MasteryRow,
    SubmissionRow,
)
from app.infrastructure.db.models.course import CourseRow
from app.infrastructure.db.models.course_question import CourseQuestionRow
from app.infrastructure.db.models.idempotency import IdempotencyRow
from app.infrastructure.db.models.job import JobRow
from app.infrastructure.db.models.material import MaterialRow
from app.infrastructure.db.models.material_result import (
    KnowledgeEditRow,
    KnowledgePointRow,
    MaterialCheckpointRow,
)
from app.infrastructure.db.repositories.account_sessions import (
    check_csrf,
    lock_account_for_session,
    lock_active_session,
    refresh_idle_expiration,
)
from app.infrastructure.db.repositories.material_jobs import job_cancelled_error
from app.infrastructure.db.repositories.materials import (
    invalidate_materials,
    knowledge_edit_snapshot,
    material_delete_impact,
)
from app.infrastructure.db.repositories.plan_data import (
    active_version,
    load_scope,
    stored_tasks,
    task_progress,
)
from app.infrastructure.db.repositories.plan_impact import (
    planning_input_impact,
    unfinished_course_tasks,
)

COURSE_LIMIT = 10


def _active_courses_for_user(user_id: str) -> Select[tuple[CourseRow]]:
    return select(CourseRow).where(CourseRow.user_id == user_id, CourseRow.deleted_at.is_(None))


def _course_for_user(user_id: str, course_id: str) -> Select[tuple[CourseRow]] | None:
    try:
        canonical_id = str(UUID(course_id))
    except ValueError:
        return None
    if canonical_id != course_id:
        return None
    return select(CourseRow).where(CourseRow.user_id == user_id, CourseRow.id == course_id)


def _active_course_for_user(user_id: str, course_id: str) -> Select[tuple[CourseRow]] | None:
    query = _course_for_user(user_id, course_id)
    return query.where(CourseRow.deleted_at.is_(None)) if query is not None else None


def _require_course_revision(course: CourseRow, revision: int) -> None:
    if course.revision != revision:
        raise ContractError(
            "VERSION_CONFLICT",
            "课程已更新，请刷新后重试。",
            details={"expectedRevision": revision, "currentRevision": course.revision},
        )


async def _replace_course_scope(
    database: AsyncSession,
    course: CourseRow,
    point_ids: list[str],
    now: datetime,
) -> set[str]:
    scope = await load_scope(database, course.user_id, [course.id])
    selected = set(point_ids)
    if any(
        point_id not in scope.points
        or (
            scope.points[point_id].origin != "manual"
            and not any(source.valid for source in scope.sources.get(point_id, ()))
        )
        for point_id in selected
    ):
        raise ContractError(
            "INVALID_INPUT",
            "复习范围只能包含本课程的有效知识点。",
            details={"field": "includedKnowledgePointIds"},
        )

    changed = set()
    for point in scope.points.values():
        included = point.id in selected
        if point.included == included:
            continue
        before = knowledge_edit_snapshot(point, scope.sources.get(point.id, ()))
        point.included = included
        point.revision += 1
        database.add(
            KnowledgeEditRow(
                knowledge_point_id=point.id,
                revision=point.revision,
                edited_at=now,
                before=before,
                after={**before, "included": included},
            )
        )
        changed.add(point.id)
    return changed


async def _course_plan_impact(
    database: AsyncSession,
    course: CourseRow,
    exam_or_priority_changed: bool,
    changed_point_ids: set[str],
) -> PlanImpact:
    active = None
    if exam_or_priority_changed or changed_point_ids:
        active = await active_version(database, course.user_id)
    if active is None or course.id not in active.course_ids:
        return PlanImpact(review_suggested=False, affected_task_keys=[], reasons=[])

    progress = await task_progress(database, course.user_id)
    affected = []
    for task in stored_tasks(active):
        if task.course_id != course.id:
            continue
        record = progress.get(task.task_key)
        status = record.status if record is not None else task.status
        if status != "completed" and (
            exam_or_priority_changed or changed_point_ids.intersection(task.knowledge_point_ids)
        ):
            affected.append(task.task_key)
    return PlanImpact(
        review_suggested=True,
        affected_task_keys=sorted(affected),
        reasons=["PLANNING_INPUT_CHANGED"],
    )


async def _delete_snapshot(database: AsyncSession, row: CourseRow) -> CourseDeletePreviewSnapshot:
    ids = (
        await database.scalars(
            select(MaterialRow.id).where(
                MaterialRow.course_id == row.id,
                MaterialRow.user_id == row.user_id,
                MaterialRow.deleted_at.is_(None),
            )
        )
    ).all()
    impact = await material_delete_impact(database, ids)
    assessment_ids = tuple(
        await database.scalars(select(AssessmentRow.id).where(AssessmentRow.course_id == row.id))
    )
    submission_ids = tuple(
        await database.scalars(
            select(SubmissionRow.id).where(SubmissionRow.assessment_id.in_(assessment_ids))
        )
    )
    tasks = await unfinished_course_tasks(database, row.user_id, row.id)
    return CourseDeletePreviewSnapshot(
        row.user_id,
        row.id,
        row.revision,
        replace(
            impact,
            assessment_ids=assessment_ids,
            submission_ids=submission_ids,
            affected_task_keys=tuple(sorted(task.task_key for task in tasks)),
        ),
    )


class PostgresCourseRepository:
    def __init__(
        self, sessions: async_sessionmaker, delete_preview_signer: DeletePreviewSigner | None
    ) -> None:
        self.sessions = sessions
        self.delete_preview_signer = delete_preview_signer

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
        try:
            async with self.sessions.begin() as database:
                user = await lock_account_for_session(database, token_hash)
                session, now = await lock_active_session(database, token_hash)
                query = _active_course_for_user(user.id, course_id)
                row = await database.scalar(query) if query is not None else None
                if row is None:
                    return None
                refresh_idle_expiration(session, now)
                return await _delete_snapshot(database, row)
        except (InterfaceError, OperationalError):
            raise ContractError("SERVICE_UNAVAILABLE", "数据库暂不可用。", True) from None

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

    async def delete_course(
        self,
        token_hash: bytes,
        csrf_token: str | None,
        course_id: str,
        delete_token: str,
        idempotency_key: str,
        request_hash: bytes,
    ) -> DeleteResponse:
        try:
            async with self.sessions.begin() as database:
                user = await lock_account_for_session(database, token_hash)
                current_session, now = await lock_active_session(database, token_hash)
                check_csrf(current_session, csrf_token)

                query = _course_for_user(user.id, course_id)
                row = await database.scalar(query.with_for_update()) if query is not None else None
                if row is None:
                    raise ContractError("NOT_FOUND", "课程不存在。")

                method, path = "DELETE", f"/api/courses/{row.id}"
                previous = await database.get(
                    IdempotencyRow, (user.id, method, path, idempotency_key)
                )
                if previous is not None:
                    if previous.request_hash != request_hash:
                        raise ContractError(
                            "IDEMPOTENCY_CONFLICT", "该幂等键已用于不同的删除请求。"
                        )
                    refresh_idle_expiration(current_session, now)
                    return DeleteResponse.model_validate(previous.response_body)
                if row.deleted_at is not None:
                    raise ContractError("NOT_FOUND", "课程不存在。")
                if self.delete_preview_signer is None:
                    raise ContractError("SERVICE_UNAVAILABLE", "课程删除尚未配置。")

                now = (await database.execute(select(func.clock_timestamp()))).scalar_one()
                claims = self.delete_preview_signer.verify(delete_token, now)
                snapshot = await _delete_snapshot(database, row)
                if (
                    claims is None
                    or (claims.user_id, claims.resource_type, claims.resource_id)
                    != (user.id, "course", row.id)
                    or claims.impact_hash != snapshot.impact.fingerprint()
                ):
                    raise ContractError("DELETE_PREVIEW_STALE", "删除预览已失效，请重新预览。")
                if claims.revision != row.revision:
                    raise ContractError(
                        "VERSION_CONFLICT",
                        "课程已更新，请重新预览。",
                        details={
                            "expectedRevision": claims.revision,
                            "currentRevision": row.revision,
                        },
                    )
                await invalidate_materials(database, snapshot.impact.material_ids, now)
                job_ids = (
                    select(AssessmentJobRow.job_id)
                    .where(AssessmentJobRow.course_id == row.id)
                    .union_all(
                        select(CourseQuestionRow.job_id).where(
                            CourseQuestionRow.course_id == row.id
                        )
                    )
                )
                await database.execute(
                    update(JobRow)
                    .where(JobRow.id.in_(job_ids), JobRow.status == "pending")
                    .values(
                        cancel_requested=True,
                        status="cancelled",
                        error=job_cancelled_error(row.id),
                    )
                )
                await database.execute(
                    update(JobRow)
                    .where(JobRow.id.in_(job_ids), JobRow.status == "running")
                    .values(cancel_requested=True)
                )
                await database.execute(
                    delete(MaterialCheckpointRow).where(MaterialCheckpointRow.job_id.in_(job_ids))
                )
                await database.execute(
                    delete(AssessmentRow).where(AssessmentRow.course_id == row.id)
                )
                await database.execute(
                    delete(CourseQuestionRow).where(CourseQuestionRow.course_id == row.id)
                )
                for assessment_id in snapshot.impact.assessment_ids:
                    await database.execute(
                        delete(IdempotencyRow).where(
                            IdempotencyRow.user_id == user.id,
                            IdempotencyRow.path.startswith(f"/api/assessments/{assessment_id}/"),
                        )
                    )
                point_ids = select(KnowledgePointRow.id).where(
                    KnowledgePointRow.course_id == row.id
                )
                await database.execute(
                    delete(MasteryRow).where(MasteryRow.knowledge_point_id.in_(point_ids))
                )

                row.deleted_at = now
                row.revision += 1
                user.input_revision += 1
                refresh_idle_expiration(current_session, now)
                response = DeleteResponse(
                    resource_type="course",
                    resource_id=row.id,
                    deleted=True,
                    counts=snapshot.counts(),
                    input_revision=user.input_revision,
                    plan_impact=planning_input_impact(snapshot.impact.affected_task_keys),
                )
                database.add(
                    IdempotencyRow(
                        user_id=user.id,
                        method=method,
                        path=path,
                        key=idempotency_key,
                        request_hash=request_hash,
                        status_code=200,
                        response_body=response.model_dump(mode="json"),
                    )
                )
                return response
        except (InterfaceError, OperationalError):
            raise ContractError("SERVICE_UNAVAILABLE", "数据库暂不可用。", True) from None

    async def update_diagnostic_decision(
        self,
        token_hash: bytes,
        csrf_token: str | None,
        course_id: str,
        payload: DiagnosticDecisionRequest,
    ) -> DiagnosticDecisionResponse:
        try:
            async with self.sessions.begin() as database:
                user = await lock_account_for_session(database, token_hash)
                session, now = await lock_active_session(database, token_hash)
                check_csrf(session, csrf_token)
                query = _active_course_for_user(user.id, course_id)
                row = await database.scalar(query.with_for_update()) if query is not None else None
                if row is None:
                    raise ContractError("NOT_FOUND", "课程不存在。")
                _require_course_revision(row, payload.revision)
                if row.diagnostic_decision != payload.decision:
                    row.diagnostic_decision = payload.decision
                    row.revision += 1
                refresh_idle_expiration(session, now)
                return DiagnosticDecisionResponse(
                    course_id=row.id,
                    diagnostic_decision=row.diagnostic_decision,
                    revision=row.revision,
                )
        except (InterfaceError, OperationalError):
            raise ContractError("SERVICE_UNAVAILABLE", "数据库暂不可用。", True) from None

    async def update_course(
        self,
        token_hash: bytes,
        csrf_token: str | None,
        course_id: str,
        payload: CoursePatchRequest,
    ) -> CourseMutationResponse:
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
                _require_course_revision(row, payload.revision)
                changed_point_ids: set[str] = set()
                if isinstance(payload.included_knowledge_point_ids, list):
                    changed_point_ids = await _replace_course_scope(
                        database, row, payload.included_knowledge_point_ids, now
                    )

                changes = {
                    field: value for field, value in fields.items() if value != getattr(row, field)
                }
                for field, value in changes.items():
                    setattr(row, field, value)
                if changes or changed_point_ids:
                    row.revision += 1
                exam_or_priority_changed = bool(changes.keys() & {"exam_at", "priority"})
                if exam_or_priority_changed or changed_point_ids:
                    user.input_revision += 1
                impact = await _course_plan_impact(
                    database, row, exam_or_priority_changed, changed_point_ids
                )
                refresh_idle_expiration(current_session, now)
                return CourseMutationResponse(
                    course=Course.model_validate(row, from_attributes=True),
                    input_revision=user.input_revision,
                    plan_impact=impact,
                )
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
