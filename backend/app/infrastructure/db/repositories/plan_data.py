from collections import defaultdict
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from json import dumps
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.errors import ContractError
from app.application.schemas.agent import PlanningInput
from app.application.schemas.agent.common import (
    CourseSnapshot,
    KnowledgeRef,
    MasterySnapshot,
    RemainingTask,
)
from app.application.schemas.api.generated import SourceRef, StudyTask
from app.domain.scheduling.availability import expand_availability
from app.domain.scheduling.constraints import ceil_minute
from app.domain.scheduling.rhythm import interval_days
from app.domain.scheduling.schemas import (
    CompletedTask,
    DayLimit,
    ScheduleCourse,
    ScheduleInput,
    ScheduleTask,
    TimeWindow,
)
from app.domain.validation import canonical_uuid
from app.infrastructure.db.models.assessment import MasteryRow
from app.infrastructure.db.models.availability import AvailabilityRow
from app.infrastructure.db.models.course import CourseRow
from app.infrastructure.db.models.material import MaterialRow
from app.infrastructure.db.models.material_result import (
    KnowledgePointRow,
    KnowledgeSourceRow,
    MaterialChunkRow,
)
from app.infrastructure.db.models.model_consent import ModelConsentRow
from app.infrastructure.db.models.plan import PlanTaskProgressRow, PlanVersionRow
from app.infrastructure.db.models.user import UserRow

PLAN_JOB_KINDS = frozenset({"plan_generation", "replan"})
PLAN_BUDGET_MICROS = 500_000
def timestamp(value: datetime) -> datetime:
    return value.astimezone(UTC).replace(microsecond=0)


def planning_now(value: datetime) -> datetime:
    return timestamp(value) + timedelta(seconds=1 if value.microsecond else 0)


async def require_plan_consent(
    database: AsyncSession,
    user_id: str,
    course_ids: list[str],
    consent_id: str,
    now: datetime,
) -> None:
    row = await database.get(ModelConsentRow, consent_id) if canonical_uuid(consent_id) else None
    details = {"purpose": "plan_generation", "courseIds": course_ids}
    if (
        row is None
        or row.user_id != user_id
        or not row.covers("plan_generation", course_ids)
    ):
        raise ContractError(
            "MODEL_CONSENT_REQUIRED", "请先授权本次规划所选的课程。", details=details
        )
    if row.revoked_at is not None:
        raise ContractError("MODEL_CONSENT_REVOKED", "规划授权已被撤销。", details=details)
    if row.expires_at <= now:
        raise ContractError("MODEL_CONSENT_REQUIRED", "规划授权已过期。", details=details)


async def active_version(database: AsyncSession, user_id: str) -> PlanVersionRow | None:
    return await database.scalar(
        select(PlanVersionRow).where(
            PlanVersionRow.user_id == user_id, PlanVersionRow.status == "active"
        )
    )


async def task_progress(database: AsyncSession, user_id: str) -> dict[str, PlanTaskProgressRow]:
    rows = await database.scalars(
        select(PlanTaskProgressRow).where(PlanTaskProgressRow.user_id == user_id)
    )
    return {item.task_key: item for item in rows}


def stored_tasks(row: PlanVersionRow | None) -> list[StudyTask]:
    return [] if row is None else [StudyTask.model_validate_json(dumps(item)) for item in row.tasks]


@dataclass
class Scope:
    courses: dict[str, CourseRow]
    points: dict[str, KnowledgePointRow]
    sources: dict[str, list[SourceRef]]
    mastery: dict[str, MasteryRow]

    def ordered_courses(self) -> list[CourseRow]:
        return sorted(
            self.courses.values(), key=lambda row: (row.exam_at is None, row.exam_at, row.id)
        )

    def source_refs(self, point_ids: list[str]) -> list[SourceRef]:
        refs = {ref.chunk_id: ref for point in point_ids for ref in self.sources.get(point, ())}
        return [refs[key] for key in sorted(refs)]

    def source_available(self, point_id: str, kind: str) -> bool:
        point = self.points.get(point_id)
        return (
            point is not None
            and point.included
            and (
                any(ref.valid for ref in self.sources.get(point_id, ()))
                or (point.origin == "manual" and kind == "review")
            )
        )


async def load_scope(
    database: AsyncSession, user_id: str, course_ids: list[str] | None = None
) -> Scope:
    query = select(CourseRow).where(CourseRow.user_id == user_id, CourseRow.deleted_at.is_(None))
    if course_ids is not None:
        query = query.where(CourseRow.id.in_([key for key in course_ids if canonical_uuid(key)]))
    courses = {row.id: row for row in await database.scalars(query.order_by(CourseRow.id))}
    point_records = (
        await database.execute(
            select(KnowledgePointRow, MasteryRow)
            .outerjoin(MasteryRow, MasteryRow.knowledge_point_id == KnowledgePointRow.id)
            .where(KnowledgePointRow.course_id.in_(courses))
            .order_by(KnowledgePointRow.id)
        )
    ).all()
    points = {row.id: row for row, _ in point_records}
    mastery = {row.id: score for row, score in point_records if score is not None}
    refs = (
        await database.execute(
            select(
                KnowledgeSourceRow.knowledge_point_id,
                MaterialChunkRow.id.label("chunk_id"),
                MaterialChunkRow.page,
                MaterialChunkRow.valid,
                MaterialRow.id.label("material_id"),
                MaterialRow.course_id,
                MaterialRow.file_name,
                MaterialRow.status,
                MaterialRow.deleted_at,
            )
            .select_from(KnowledgeSourceRow)
            .join(MaterialChunkRow, MaterialChunkRow.id == KnowledgeSourceRow.chunk_id)
            .join(MaterialRow, MaterialRow.id == MaterialChunkRow.material_id)
            .where(
                KnowledgeSourceRow.knowledge_point_id.in_(points),
                KnowledgeSourceRow.current.is_(True),
                MaterialRow.user_id == user_id,
            )
            .order_by(MaterialChunkRow.id)
        )
    ).all()
    sources: dict[str, list[SourceRef]] = defaultdict(list)
    for source in refs:
        if source.course_id == points[source.knowledge_point_id].course_id:
            sources[source.knowledge_point_id].append(
                SourceRef(
                    chunk_id=source.chunk_id,
                    material_id=source.material_id,
                    file_name=source.file_name,
                    page=source.page,
                    valid=source.valid and source.status == "ready" and source.deleted_at is None,
                )
            )
    return Scope(courses, points, dict(sources), mastery)


@dataclass(frozen=True)
class Timing:
    timezone: str
    planning_start: datetime
    windows: list[TimeWindow]
    daily_limits: list[DayLimit]


async def timing(
    database: AsyncSession,
    user_id: str,
    now: datetime,
    last: datetime,
    *,
    from_at: datetime | None = None,
) -> Timing:
    stored = await database.get(AvailabilityRow, user_id)
    if stored is None:
        return Timing("Asia/Shanghai", ceil_minute(now), [], [])
    weekly: dict[int, list[tuple[str, str]]] = defaultdict(list)
    for item in stored.weekly_slots:
        weekly[item["weekday"]].append((item["start"], item["end"]))
    overrides = {
        date.fromisoformat(item["date"]): (
            [(slot["start"], slot["end"]) for slot in item["slots"]],
            item.get("dailyLimitMinutes"),
        )
        for item in stored.date_overrides
    }
    try:
        windows, limits = expand_availability(
            stored.timezone,
            max(from_at or now, stored.planning_start_at),
            last,
            stored.daily_limit_minutes,
            weekly,
            overrides,
        )
    except ValueError:
        raise ContractError("INVALID_INPUT", "可用时间包含当地时区不存在的时刻。") from None
    return Timing(stored.timezone, stored.planning_start_at, windows, limits)


def exam_courses(scope: Scope, course_ids: list[str], now: datetime) -> list[ScheduleCourse]:
    if set(course_ids) != set(scope.courses):
        raise ContractError("NOT_FOUND", "所选课程不存在。")
    if any(row.exam_at is None or row.exam_at <= now for row in scope.courses.values()):
        raise ContractError(
            "INVALID_INPUT", "所选课程必须设置尚未开始的考试。", details={"field": "courseIds"}
        )
    return [
        ScheduleCourse(course_id=row.id, priority=row.priority, exam_at=row.exam_at)
        for row in scope.courses.values()
    ]


def mastery_snapshot(point_id: str, row: MasteryRow | None) -> MasterySnapshot:
    measured = row.measured_score if row is not None else None
    self_score = row.self_assessment if row is not None else None
    return MasterySnapshot(
        knowledge_point_id=point_id,
        basis="self_assessment"
        if self_score is not None
        else "measurement"
        if measured is not None
        else "unknown",
        score=self_score if self_score is not None else measured,
        sample_count=row.sample_count if measured is not None else 0,
    )


def completion_history(
    tasks: list[StudyTask], progress: dict[str, PlanTaskProgressRow]
) -> list[CompletedTask]:
    return [
        CompletedTask(
            task_key=task.task_key, completed_at=timestamp(progress[task.task_key].completed_at)
        )
        for task in tasks
        if task.task_key in progress and progress[task.task_key].completed_at is not None
    ]


def schedule_input(
    courses: list[ScheduleCourse],
    time: Timing,
    now: datetime,
    tasks: list[ScheduleTask],
    completed: list[CompletedTask],
) -> ScheduleInput:
    return ScheduleInput(
        schema_version="1.0",
        timezone=time.timezone,
        now_at=planning_now(now),
        planning_start_at=time.planning_start,
        courses=courses,
        availability=time.windows,
        daily_limits=time.daily_limits,
        tasks=tasks,
        completed_tasks=completed,
        fixed_busy_windows=[],
        fixed_daily_used=[],
    )


def with_rhythm(
    data: ScheduleInput, scope: Scope, minutes: int, sprint: int, instruction: str | None
) -> ScheduleInput:
    lines = (instruction or "").splitlines()
    zone = ZoneInfo(data.timezone)
    due = {}
    exams = {c.course_id: c.exam_at.astimezone(zone).date() for c in data.courses}
    for key, row in scope.mastery.items():
        score = mastery_snapshot(key, row).score
        if score is not None and row.measured_at is not None:
            target = row.measured_at.astimezone(zone).date() + timedelta(
                days=interval_days(score, row.sample_count)
            )
            point = scope.points.get(key)
            exam = exams.get(point.course_id) if point else None
            due[key] = min(target, exam - timedelta(days=1)) if exam else target
    return data.model_copy(
        update={
            "balanced": True,
            "focus_minutes": 0 if "关闭自动休息" in lines else minutes,
            "sprint_days": sprint,
            "spaced": "关闭智能间隔复习" not in lines,
            "review_dates": due,
        }
    )


def build_planning_snapshot(
    user: UserRow,
    current: PlanVersionRow | None,
    scope: Scope,
    courses: list[ScheduleCourse],
    time: Timing,
    now: datetime,
    progress: dict[str, PlanTaskProgressRow],
    *,
    preferred_task_minutes: int = 45,
    user_instruction: str | None = None,
) -> tuple[PlanningInput, list[str]]:
    previous = stored_tasks(current)
    completed = completion_history(previous, progress)
    completed_keys = {task.task_key for task in completed}
    included = {key for key, point in scope.points.items() if point.included}
    completed_points = {
        point
        for task in previous
        if task.task_key in completed_keys and task.required
        for point in task.knowledge_point_ids
    }
    # A subsequent test can make previously completed material due again.
    if "关闭智能间隔复习" not in (user_instruction or "").splitlines():
        for item in previous:
            if item.task_key not in completed_keys:
                continue
            for key in item.knowledge_point_ids:
                row = scope.mastery.get(key)
                if (
                    row is None
                    or row.measured_at is None
                    or (
                        row.measured_at < progress[item.task_key].completed_at
                        and not (item.kind == "practice" and row.measured_at >= item.start_at)
                    )
                ):
                    continue
                score = mastery_snapshot(key, row).score
                exam = scope.courses.get(item.course_id)
                if (
                    score is not None
                    and exam
                    and exam.exam_at
                    and row.measured_at + timedelta(days=interval_days(score, row.sample_count))
                    < exam.exam_at
                ):
                    completed_points.discard(key)
    remaining = []
    excluded = []
    for task in previous:
        if task.task_key in completed_keys:
            continue
        if task.course_id not in scope.courses or not set(task.knowledge_point_ids) <= included:
            excluded.append(task.task_key)
            continue
        record = progress[task.task_key]
        remaining.append(
            RemainingTask(
                task_key=task.task_key,
                course_id=task.course_id,
                knowledge_point_ids=task.knowledge_point_ids,
                title=task.title,
                kind=task.kind,
                required=task.required,
                remaining_minutes=record.remaining_minutes,
                priority=task.priority,
                reason=task.reason,
                dependency_task_keys=task.dependency_task_keys,
                status=record.status,
            )
        )
    if any(set(task.dependency_task_keys) & set(excluded) for task in remaining):
        raise ContractError("INVALID_INPUT", "保留任务依赖已移除的任务，请先调整复习范围。")
    eligible = {key for key in included if scope.source_available(key, "review")} - completed_points
    inherited = {point for task in remaining if task.required for point in task.knowledge_point_ids}
    required = sorted(eligible | inherited)
    if not required and not remaining and not completed:
        raise ContractError("INSUFFICIENT_EVIDENCE", "所选课程没有可用于规划的复习知识点。")
    points_by_course: dict[str, list[KnowledgeRef]] = defaultdict(list)
    for key in sorted(included):
        point = scope.points[key]
        points_by_course[point.course_id].append(
            KnowledgeRef(
                knowledge_point_id=key,
                course_id=point.course_id,
                title=point.title,
                chapter=point.chapter,
                description=point.description,
                origin=point.origin,
                included=True,
                source_chunk_ids=[ref.chunk_id for ref in scope.sources.get(key, ()) if ref.valid],
            )
        )
    snapshot = PlanningInput(
        preferred_task_minutes=preferred_task_minutes,
        schema_version="1.0",
        mode="initial" if current is None else "replan",
        input_revision=user.input_revision,
        base_plan_version_id=current.id if current else None,
        now_at=planning_now(now),
        planning_start_at=time.planning_start,
        timezone=time.timezone,
        courses=[
            CourseSnapshot(
                **course.model_dump(), knowledge_points=points_by_course[course.course_id]
            )
            for course in courses
        ],
        mastery=[mastery_snapshot(key, scope.mastery.get(key)) for key in sorted(included)],
        availability=time.windows,
        daily_limits=time.daily_limits,
        remaining_tasks=remaining,
        completed_tasks=completed,
        confirmed_dependencies=[],
        required_knowledge_point_ids=required,
        excluded_task_keys=sorted(excluded),
        user_instruction=user_instruction,
    )
    return snapshot, sorted(eligible - inherited)
