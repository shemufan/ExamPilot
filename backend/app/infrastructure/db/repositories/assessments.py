from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from hashlib import sha256
from json import dumps
from uuid import uuid4

from pydantic import BaseModel
from sqlalchemy import String, cast, delete, func, select
from sqlalchemy.exc import InterfaceError, OperationalError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.application.errors import ContractError
from app.application.ports.assessments import AssessmentQuery, AssessmentWrite
from app.application.schemas.api.generated import (
    Assessment,
    AssessmentCreateRequest,
    AssessmentList,
    AssessmentResult,
    AssessmentSummary,
    DeleteCounts,
    DeletePreview,
    DeleteResponse,
    JobReceipt,
    Mastery,
    MasteryList,
    MasteryMutationResponse,
    PlanImpact,
    PublicQuestion,
    QuestionFeedbackRequest,
    QuestionFeedbackResponse,
    QuestionResult,
    SelfAssessmentRequest,
    SourceRef,
)
from app.domain.assessments import percentage
from app.domain.contract_types import OptionId
from app.domain.delete_previews import (
    DELETE_PREVIEW_TTL,
    DeleteImpact,
    DeletePreviewClaims,
    DeletePreviewSigner,
)
from app.infrastructure.db.models.assessment import (
    AssessmentJobRow,
    AssessmentQuestionRow,
    AssessmentRow,
    MasteryRow,
    SubmissionRow,
)
from app.infrastructure.db.models.course import CourseRow
from app.infrastructure.db.models.idempotency import IdempotencyRow
from app.infrastructure.db.models.job import JobRow
from app.infrastructure.db.models.material_result import KnowledgePointRow
from app.infrastructure.db.models.user import UserRow
from app.infrastructure.db.repositories.account_sessions import (
    check_csrf,
    lock_account_for_session,
    lock_active_session,
    refresh_idle_expiration,
)
from app.infrastructure.db.repositories.assessment_processing import (
    assessment_scope,
    require_assessment_consent,
)
from app.infrastructure.db.repositories.materials import _canonical_uuid, published_chunk_query

_SUBMISSION_IMPACT = DeleteCounts(
    materials=0, knowledge_points=0, assessments=0, submissions=1, affected_tasks=0
)


def _timestamp(value: datetime | None) -> datetime | None:
    return value.astimezone(UTC).replace(microsecond=0) if value is not None else None


def _plan_impact(changed: bool, reason: str = "PLANNING_INPUT_CHANGED") -> PlanImpact:
    return PlanImpact(
        review_suggested=changed, affected_task_keys=[], reasons=[reason] if changed else []
    )


def _mastery(point_id: str, row: MasteryRow | None) -> Mastery:
    measured = row.measured_score if row is not None else None
    self_score = row.self_assessment if row is not None else None
    return Mastery(
        knowledge_point_id=point_id,
        measured_score=measured,
        sample_count=row.sample_count if row is not None else 0,
        measured_at=_timestamp(row.measured_at) if row is not None else None,
        self_assessment=self_score,
        self_assessed_at=_timestamp(row.self_assessed_at) if row is not None else None,
        planning_basis=(
            "self_assessment"
            if self_score is not None
            else "measurement"
            if measured is not None
            else "unknown"
        ),
        planning_score=self_score if self_score is not None else measured,
        revision=row.revision if row is not None else 1,
    )


def _empty_mastery(point_id: str) -> MasteryRow:
    return MasteryRow(
        knowledge_point_id=point_id,
        measured_score=None,
        sample_count=0,
        measured_at=None,
        self_assessment=None,
        self_assessed_at=None,
        revision=1,
    )


def _summary(row: AssessmentRow, submission_id: str | None) -> AssessmentSummary:
    return AssessmentSummary(
        id=row.id,
        course_id=row.course_id,
        kind=row.kind,
        status=row.status,
        question_count=row.question_count,
        created_at=_timestamp(row.created_at),
        submission_id=submission_id,
    )


async def _save_replay[Result: BaseModel](
    database: AsyncSession,
    user_id: str,
    method: str,
    path: str,
    key: str,
    fingerprint: bytes,
    response: Result,
    status: int = 200,
) -> Result:
    database.add(
        IdempotencyRow(
            user_id=user_id,
            method=method,
            path=path,
            key=key,
            request_hash=fingerprint,
            status_code=status,
            response_body=response.model_dump(mode="json"),
        )
    )
    return response


async def _replay[Result: BaseModel](
    database: AsyncSession,
    user_id: str,
    method: str,
    path: str,
    key: str,
    fingerprint: bytes,
    model: type[Result],
) -> Result | None:
    previous = await database.get(IdempotencyRow, (user_id, method, path, key))
    if previous is None:
        return None
    if previous.request_hash != fingerprint:
        raise ContractError("IDEMPOTENCY_CONFLICT", "该幂等键已用于其他请求。")
    return model.model_validate_json(dumps(previous.response_body))


def _fingerprint(value: object) -> bytes:
    return sha256(dumps(value, sort_keys=True, separators=(",", ":")).encode("utf-8")).digest()


async def _course(database: AsyncSession, user_id: str, course_id: str) -> CourseRow:
    row = await database.get(CourseRow, course_id) if _canonical_uuid(course_id) else None
    if row is None or row.user_id != user_id or row.deleted_at is not None:
        raise ContractError("NOT_FOUND", "课程不存在。")
    return row


async def _assessment(
    database: AsyncSession, user_id: str, assessment_id: str, *, include_deleted: bool = False
) -> tuple[AssessmentRow, CourseRow]:
    if _canonical_uuid(assessment_id):
        match = (
            await database.execute(
                select(AssessmentRow, CourseRow)
                .join(CourseRow, CourseRow.id == AssessmentRow.course_id)
                .where(
                    AssessmentRow.id == assessment_id,
                    CourseRow.user_id == user_id,
                    CourseRow.deleted_at.is_(None),
                )
            )
        ).one_or_none()
        if match is not None and (include_deleted or match[0].status != "deleted"):
            return match[0], match[1]
    raise ContractError("NOT_FOUND", "测验不存在。")


async def _questions(database: AsyncSession, assessment_id: str) -> list[AssessmentQuestionRow]:
    return list(
        await database.scalars(
            select(AssessmentQuestionRow)
            .where(AssessmentQuestionRow.assessment_id == assessment_id)
            .order_by(AssessmentQuestionRow.position)
        )
    )


async def _submission(database: AsyncSession, assessment_id: str) -> SubmissionRow | None:
    return await database.scalar(
        select(SubmissionRow).where(SubmissionRow.assessment_id == assessment_id)
    )


async def _valid_sources(
    database: AsyncSession, course: CourseRow, questions: list[AssessmentQuestionRow]
) -> set[str]:
    ids = {source["chunkId"] for question in questions for source in question.sources}
    published = published_chunk_query(course.user_id, course.id).subquery()
    return set(await database.scalars(select(published.c.id).where(published.c.id.in_(ids))))


async def _live_points(database: AsyncSession, point_ids: list[str]) -> list[str]:
    ids = await database.scalars(
        select(KnowledgePointRow.id).where(KnowledgePointRow.id.in_(point_ids))
    )
    live = set(ids)
    return [point_id for point_id in point_ids if point_id in live]


async def _masteries(database: AsyncSession, point_ids: list[str]) -> list[Mastery]:
    point_ids = await _live_points(database, point_ids)
    rows = await database.scalars(
        select(MasteryRow).where(MasteryRow.knowledge_point_id.in_(point_ids))
    )
    by_id = {row.knowledge_point_id: row for row in rows}
    return [_mastery(point_id, by_id.get(point_id)) for point_id in point_ids]


async def _recompute_mastery(database: AsyncSession, point_ids: list[str]) -> bool:
    await database.flush()
    point_ids = await _live_points(database, point_ids)
    if not point_ids:
        return False
    point = AssessmentQuestionRow.knowledge_point_id
    option = SubmissionRow.answers.op("->>", return_type=String())(
        cast(AssessmentQuestionRow.id, String)
    )
    rank = func.dense_rank().over(
        partition_by=point, order_by=(SubmissionRow.submitted_at.desc(), SubmissionRow.id)
    )
    latest = (
        select(
            point.label("point_id"),
            SubmissionRow.submitted_at,
            (option == AssessmentQuestionRow.correct_option_id).label("correct"),
            rank.label("rank"),
        )
        .select_from(AssessmentQuestionRow)
        .join(SubmissionRow, SubmissionRow.assessment_id == AssessmentQuestionRow.assessment_id)
        .where(point.in_(point_ids), AssessmentQuestionRow.validity == "valid")
        .subquery()
    )
    rows = await database.execute(
        select(
            latest.c.point_id,
            latest.c.submitted_at,
            func.count(),
            func.count().filter(latest.c.correct),
        )
        .where(latest.c.rank == 1)
        .group_by(latest.c.point_id, latest.c.submitted_at)
    )
    measured = {
        point_id: (percentage(correct, count), count, at) for point_id, at, count, correct in rows
    }
    existing = {
        row.knowledge_point_id: row
        for row in await database.scalars(
            select(MasteryRow).where(MasteryRow.knowledge_point_id.in_(point_ids))
        )
    }
    changed = False
    for point_id in point_ids:
        score, count, at = measured.get(point_id, (None, 0, None))
        row = existing.get(point_id)
        if row is None:
            if not count:
                continue
            row = _empty_mastery(point_id)
            database.add(row)
        if (row.measured_score, row.sample_count, row.measured_at) == (score, count, at):
            continue
        row.measured_score, row.sample_count, row.measured_at = score, count, at
        row.revision += 1
        changed = True
    await database.flush()
    return changed


async def _result(
    database: AsyncSession,
    assessment: AssessmentRow,
    course: CourseRow,
    submission: SubmissionRow,
    *,
    suggested: bool | None = None,
) -> AssessmentResult:
    questions = await _questions(database, assessment.id)
    current_sources = await _valid_sources(database, course, questions)
    items = []
    for question in questions:
        selected = submission.answers[question.id]
        valid = question.validity == "valid"
        items.append(
            QuestionResult(
                question_id=question.id,
                knowledge_point_id=question.knowledge_point_id,
                selected_option_id=selected,
                correct_option_id=question.correct_option_id,
                is_correct=(selected == question.correct_option_id) if valid else None,
                validity=question.validity,
                explanation=question.explanation,
                sources=[
                    SourceRef.model_validate(
                        {**source, "valid": source["chunkId"] in current_sources}
                    )
                    for source in question.sources
                ],
            )
        )
    valid_count = sum(item.validity == "valid" for item in items)
    correct = sum(item.is_correct is True for item in items)
    return AssessmentResult(
        assessment_id=assessment.id,
        submission_id=submission.id,
        submitted_at=_timestamp(submission.submitted_at),
        score=percentage(correct, valid_count),
        valid_question_count=valid_count,
        correct_count=correct,
        question_results=items,
        mastery_updates=await _masteries(
            database, sorted({item.knowledge_point_id for item in items})
        ),
        plan_impact=_plan_impact(valid_count > 0 if suggested is None else suggested),
    )


class PostgresAssessments:
    def __init__(self, sessions: async_sessionmaker, signer: DeletePreviewSigner | None) -> None:
        self.sessions = sessions
        self.signer = signer

    @asynccontextmanager
    async def _reading(
        self, token_hash: bytes
    ) -> AsyncIterator[tuple[AsyncSession, str, datetime]]:
        try:
            async with self.sessions.begin() as database:
                session, now = await lock_active_session(database, token_hash)
                yield database, session.user_id, now
                refresh_idle_expiration(session, now)
        except (InterfaceError, OperationalError):
            raise ContractError("SERVICE_UNAVAILABLE", "数据库暂不可用。", True) from None

    @asynccontextmanager
    async def _writing(
        self, auth: AssessmentWrite
    ) -> AsyncIterator[tuple[AsyncSession, UserRow, datetime]]:
        try:
            async with self.sessions.begin() as database:
                user = await lock_account_for_session(database, auth.token_hash)
                session, now = await lock_active_session(database, auth.token_hash)
                check_csrf(session, auth.csrf)
                yield database, user, now
                refresh_idle_expiration(session, now)
        except (InterfaceError, OperationalError):
            raise ContractError("SERVICE_UNAVAILABLE", "数据库暂不可用。", True) from None

    async def create(
        self, auth: AssessmentWrite, course_id: str, payload: AssessmentCreateRequest
    ) -> JobReceipt:
        path = f"/api/courses/{course_id}/assessments"
        key = payload.idempotency_key
        fingerprint = _fingerprint(payload.model_dump(mode="json", exclude={"idempotency_key"}))
        async with self._writing(auth) as (database, user, now):
            course = await _course(database, user.id, course_id)
            previous = await _replay(database, user.id, "POST", path, key, fingerprint, JobReceipt)
            if previous is not None:
                return previous
            await require_assessment_consent(database, user.id, course.id, payload.consent_id, now)
            scope = await assessment_scope(database, course, payload.knowledge_point_ids)
            job_id = str(uuid4())
            database.add(
                JobRow(
                    id=job_id,
                    kind="assessment_generation",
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
                AssessmentJobRow(
                    job_id=job_id,
                    course_id=course.id,
                    kind=payload.kind,
                    question_count=payload.question_count,
                    course_revision=course.revision,
                    knowledge_point_ids=payload.knowledge_point_ids,
                    evidence_hash=scope.fingerprint(),
                )
            )
            receipt = JobReceipt(job_id=job_id, status="pending", resource_id=None)
            return await _save_replay(
                database, user.id, "POST", path, key, fingerprint, receipt, 202
            )

    async def list(
        self, token_hash: bytes, course_id: str, query: AssessmentQuery
    ) -> AssessmentList:
        async with self._reading(token_hash) as (database, user_id, _):
            course = await _course(database, user_id, course_id)
            filtered = select(AssessmentRow).where(
                AssessmentRow.course_id == course.id, AssessmentRow.status != "deleted"
            )
            if query.kind is not None:
                filtered = filtered.where(AssessmentRow.kind == query.kind)
            if query.status is not None:
                filtered = filtered.where(AssessmentRow.status == query.status)
            total = await database.scalar(select(func.count()).select_from(filtered.subquery()))
            rows = await database.execute(
                filtered.add_columns(SubmissionRow.id)
                .outerjoin(SubmissionRow, SubmissionRow.assessment_id == AssessmentRow.id)
                .order_by(AssessmentRow.created_at.desc(), AssessmentRow.id)
                .offset(min(query.offset, 2**63 - 1))
                .limit(query.limit)
            )
            return AssessmentList(
                items=[_summary(row, sub_id) for row, sub_id in rows], total=total or 0
            )

    async def get(self, token_hash: bytes, assessment_id: str) -> Assessment:
        async with self._reading(token_hash) as (database, user_id, _):
            assessment, _ = await _assessment(database, user_id, assessment_id)
            submission = await _submission(database, assessment.id)
            questions = await _questions(database, assessment.id)
            return Assessment(
                **_summary(assessment, submission.id if submission else None).model_dump(
                    by_alias=False
                ),
                questions=[
                    PublicQuestion(
                        id=q.id,
                        knowledge_point_id=q.knowledge_point_id,
                        stem=q.stem,
                        options=q.options,
                    )
                    for q in questions
                ],
            )

    async def submit(
        self, auth: AssessmentWrite, assessment_id: str, answers: dict[str, OptionId], key: str
    ) -> AssessmentResult:
        path = f"/api/assessments/{assessment_id}/submissions"
        fingerprint = _fingerprint(answers)
        async with self._writing(auth) as (database, user, now):
            assessment, course = await _assessment(
                database, user.id, assessment_id, include_deleted=True
            )
            if assessment.status == "deleted":
                raise ContractError("INVALID_STATE", "测验已删除。")
            previous = await _replay(
                database, user.id, "POST", path, key, fingerprint, AssessmentResult
            )
            if previous is not None:
                return previous
            submission = await _submission(database, assessment.id)
            if submission is not None:
                if submission.answers != answers:
                    raise ContractError("INVALID_STATE", "该测验已有不同答卷。")
                result = await _result(database, assessment, course, submission)
            else:
                questions = await _questions(database, assessment.id)
                if set(answers) != {item.id for item in questions}:
                    raise ContractError("INVALID_ANSWERS", "必须为本试卷的每道题提交一个答案。")
                valid_sources = await _valid_sources(database, course, questions)
                for question in questions:
                    if any(source["chunkId"] not in valid_sources for source in question.sources):
                        question.validity = "invalid"
                submission = SubmissionRow(
                    id=str(uuid4()), assessment_id=assessment.id, answers=answers, submitted_at=now
                )
                database.add(submission)
                assessment.status = "submitted"
                assessment.revision += 1
                if (
                    assessment.kind == "diagnostic"
                    and any(q.validity == "valid" for q in questions)
                    and course.diagnostic_decision != "completed"
                ):
                    course.diagnostic_decision = "completed"
                    course.revision += 1
                changed = await _recompute_mastery(
                    database, sorted({q.knowledge_point_id for q in questions})
                )
                if changed:
                    user.input_revision += 1
                result = await _result(database, assessment, course, submission, suggested=changed)
            return await _save_replay(database, user.id, "POST", path, key, fingerprint, result)

    async def results(self, token_hash: bytes, assessment_id: str) -> AssessmentResult:
        async with self._reading(token_hash) as (database, user_id, _):
            assessment, course = await _assessment(database, user_id, assessment_id)
            submission = await _submission(database, assessment.id)
            if submission is None:
                raise ContractError("INVALID_STATE", "交卷后才能查看答案。")
            return await _result(database, assessment, course, submission)

    async def feedback(
        self,
        auth: AssessmentWrite,
        assessment_id: str,
        question_id: str,
        payload: QuestionFeedbackRequest,
    ) -> QuestionFeedbackResponse:
        path = f"/api/assessments/{assessment_id}/questions/{question_id}/feedback"
        key = payload.idempotency_key
        fingerprint = _fingerprint(payload.reason)
        async with self._writing(auth) as (database, user, _):
            assessment, course = await _assessment(database, user.id, assessment_id)
            question = (
                await database.get(AssessmentQuestionRow, question_id)
                if _canonical_uuid(question_id)
                else None
            )
            if question is None or question.assessment_id != assessment.id:
                raise ContractError("NOT_FOUND", "试题不存在。")
            submission = await _submission(database, assessment.id)
            if submission is None:
                raise ContractError("INVALID_STATE", "交卷后才能反馈试题。")
            previous = await _replay(
                database, user.id, "POST", path, key, fingerprint, QuestionFeedbackResponse
            )
            if previous is not None:
                return previous
            changed = False
            if question.feedback_id is not None:
                if question.feedback_reason != payload.reason:
                    raise ContractError("INVALID_STATE", "该试题已有不同的反馈。")
            else:
                question.feedback_id = str(uuid4())
                question.feedback_reason = payload.reason
                question.validity = "pending_review"
                assessment.revision += 1
                changed = await _recompute_mastery(database, [question.knowledge_point_id])
                if changed:
                    user.input_revision += 1
            result = QuestionFeedbackResponse(
                feedback_id=question.feedback_id,
                question_id=question.id,
                validity="pending_review",
                result=await _result(database, assessment, course, submission, suggested=changed),
            )
            return await _save_replay(database, user.id, "POST", path, key, fingerprint, result)

    async def mastery(self, token_hash: bytes, course_id: str) -> MasteryList:
        async with self._reading(token_hash) as (database, user_id, _):
            course = await _course(database, user_id, course_id)
            point_ids = list(
                await database.scalars(
                    select(KnowledgePointRow.id)
                    .where(KnowledgePointRow.course_id == course.id)
                    .order_by(
                        KnowledgePointRow.chapter, KnowledgePointRow.title, KnowledgePointRow.id
                    )
                )
            )
            items = await _masteries(database, point_ids)
            return MasteryList(items=items, total=len(items))

    async def self_assessment(
        self, auth: AssessmentWrite, point_id: str, payload: SelfAssessmentRequest
    ) -> MasteryMutationResponse:
        async with self._writing(auth) as (database, user, now):
            point = (
                await database.get(KnowledgePointRow, point_id)
                if _canonical_uuid(point_id)
                else None
            )
            if point is None:
                raise ContractError("NOT_FOUND", "知识点不存在。")
            await _course(database, user.id, point.course_id)
            row = await database.get(MasteryRow, point_id)
            # The list contract exposes a positive revision for the projected unknown record.
            accepted = (0, 1) if row is None else (row.revision,)
            if payload.revision not in accepted:
                raise ContractError(
                    "VERSION_CONFLICT",
                    "掌握记录已更新，请刷新后重试。",
                    details={
                        "expectedRevision": payload.revision,
                        "currentRevision": accepted[-1],
                    },
                )
            old_score = row.self_assessment if row is not None else None
            changed = old_score != payload.score
            if changed:
                if row is None:
                    row = _empty_mastery(point.id)
                    database.add(row)
                row.self_assessment = payload.score
                row.self_assessed_at = now if payload.score is not None else None
                row.revision += 1
                user.input_revision += 1
            return MasteryMutationResponse(
                mastery=_mastery(point.id, row),
                input_revision=user.input_revision,
                plan_impact=_plan_impact(changed),
            )

    async def preview_delete(
        self, token_hash: bytes, assessment_id: str, submission_id: str
    ) -> DeletePreview:
        async with self._reading(token_hash) as (database, user_id, now):
            assessment, _ = await _assessment(database, user_id, assessment_id)
            submission = await _submission(database, assessment.id)
            if submission is None or submission.id != submission_id:
                raise ContractError("NOT_FOUND", "答卷不存在。")
            if self.signer is None:
                raise ContractError("SERVICE_UNAVAILABLE", "答卷删除尚未配置。")
            expires_at = _timestamp(now + DELETE_PREVIEW_TTL)
            claims = DeletePreviewClaims(
                user_id=user_id,
                resource_type="submission",
                resource_id=submission.id,
                expires_at=expires_at,
                revision=assessment.revision,
                impact_hash=DeleteImpact(submission_ids=(submission.id,)).fingerprint(),
            )
            return DeletePreview(
                resource_type="submission",
                resource_id=submission.id,
                delete_token=self.signer.sign(claims),
                expires_at=expires_at,
                counts=_SUBMISSION_IMPACT,
                affected_task_keys=[],
                warnings=["删除答卷会重新计算关联知识点的测验指标。"],
            )

    async def delete(
        self, auth: AssessmentWrite, assessment_id: str, submission_id: str, token: str, key: str
    ) -> DeleteResponse:
        path = f"/api/assessments/{assessment_id}/submissions/{submission_id}"
        fingerprint = _fingerprint(token)
        async with self._writing(auth) as (database, user, now):
            assessment, _ = await _assessment(
                database, user.id, assessment_id, include_deleted=True
            )
            replay = await _replay(
                database, user.id, "DELETE", path, key, fingerprint, DeleteResponse
            )
            if replay is not None:
                return replay
            submission = await _submission(database, assessment.id)
            if submission is None or submission.id != submission_id:
                raise ContractError("NOT_FOUND", "答卷不存在。")
            if self.signer is None:
                raise ContractError("SERVICE_UNAVAILABLE", "答卷删除尚未配置。")
            claims = self.signer.verify(token, now)
            if (
                claims is None
                or (claims.user_id, claims.resource_type, claims.resource_id)
                != (user.id, "submission", submission.id)
                or claims.impact_hash != DeleteImpact(submission_ids=(submission.id,)).fingerprint()
            ):
                raise ContractError("DELETE_PREVIEW_STALE", "删除预览已失效，请重新预览。")
            if claims.revision != assessment.revision:
                raise ContractError(
                    "VERSION_CONFLICT",
                    "测验已更新，请重新预览。",
                    details={
                        "expectedRevision": claims.revision,
                        "currentRevision": assessment.revision,
                    },
                )
            point_ids = sorted(
                {
                    question.knowledge_point_id
                    for question in await _questions(database, assessment.id)
                }
            )
            await database.delete(submission)
            assessment.status = "deleted"
            assessment.revision += 1
            await database.execute(
                delete(IdempotencyRow).where(
                    IdempotencyRow.user_id == user.id,
                    IdempotencyRow.method == "POST",
                    ~IdempotencyRow.path.endswith("/retakes"),
                    IdempotencyRow.path.startswith(f"/api/assessments/{assessment.id}/"),
                )
            )
            changed = await _recompute_mastery(database, point_ids)
            if changed:
                user.input_revision += 1
            result = DeleteResponse(
                resource_type="submission",
                resource_id=submission_id,
                deleted=True,
                counts=_SUBMISSION_IMPACT,
                input_revision=user.input_revision,
                plan_impact=_plan_impact(changed, "MASTERY_CHANGED"),
            )
            return await _save_replay(database, user.id, "DELETE", path, key, fingerprint, result)

    async def retake(
        self, auth: AssessmentWrite, assessment_id: str, key: str
    ) -> AssessmentSummary:
        path = f"/api/assessments/{assessment_id}/retakes"
        fingerprint = _fingerprint(assessment_id)
        # _writing serializes attempts for the same account across sessions.
        async with self._writing(auth) as (database, user, now):
            source, course = await _assessment(database, user.id, assessment_id)
            previous = await _replay(
                database, user.id, "POST", path, key, fingerprint, AssessmentSummary
            )
            if previous is not None:
                return previous
            if source.status != "submitted":
                raise ContractError("INVALID_STATE", "请先提交当前试卷。")
            root_id = source.retake_of_id or source.id
            paper = await database.scalar(
                select(AssessmentRow).where(
                    AssessmentRow.retake_of_id == root_id,
                    AssessmentRow.course_id == course.id,
                    AssessmentRow.status == "ready",
                )
            )
            if paper is None:
                questions = await _questions(database, source.id)
                valid = await _valid_sources(database, course, questions)
                live_points = set(
                    await _live_points(database, list({q.knowledge_point_id for q in questions}))
                )
                eligible = [
                    q
                    for q in questions
                    if q.validity == "valid"
                    and q.knowledge_point_id in live_points
                    and q.sources
                    and all(ref["chunkId"] in valid for ref in q.sources)
                ]
                if not eligible:
                    raise ContractError("INVALID_STATE", "原卷已无有效试题，请重新生成测评。")
                paper = AssessmentRow(
                    id=str(uuid4()),
                    retake_of_id=root_id,
                    course_id=course.id,
                    kind="retest",
                    status="ready",
                    question_count=len(eligible),
                    created_at=now,
                    revision=1,
                )
                database.add(paper)
                await database.flush()
                for index, q in enumerate(eligible, start=1):
                    database.add(
                        AssessmentQuestionRow(
                            id=str(uuid4()),
                            assessment_id=paper.id,
                            position=index,
                            knowledge_point_id=q.knowledge_point_id,
                            stem=q.stem,
                            options=q.options,
                            correct_option_id=q.correct_option_id,
                            explanation=q.explanation,
                            sources=q.sources,
                            validity="valid",
                        )
                    )
            return await _save_replay(
                database, user.id, "POST", path, key, fingerprint, _summary(paper, None)
            )
