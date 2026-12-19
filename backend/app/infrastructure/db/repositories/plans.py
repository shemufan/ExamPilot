from collections import defaultdict
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime
from json import dumps
from statistics import mean
from uuid import uuid4

from pydantic.experimental.missing_sentinel import MISSING
from sqlalchemy import delete, func, select
from sqlalchemy.exc import InterfaceError, OperationalError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.application.agents.planning.router import (
    ChapterFact,
    CourseChatFact,
    MaterialFact,
    PlanChatFacts,
    SuggestedAction,
    build_chitchat_reply,
    build_plan_inspect_reply,
    fallback_classify_intent,
)
from app.application.errors import ContractError
from app.application.ports.plans import PlanWrite
from app.application.schemas.api.base import ApiRequest
from app.application.schemas.api.generated import (
    CompletionUndo,
    CourseProgress,
    CurrentPlanResponse,
    DraftDecisionRequest,
    DraftRejectionResponse,
    JobReceipt,
    PlanChatHistoryResponse,
    PlanChatMessage,
    PlanChatMessageCreateRequest,
    PlanChatRouteRequest,
    PlanChatRouteResponse,
    PlanConfirmationResponse,
    PlanCreateRequest,
    PlanDraft,
    PlanDraftList,
    PlanDraftPatchRequest,
    PlanDraftSummary,
    PlanImpact,
    PlanVersion,
    PlanVersionActivateRequest,
    PlanVersionList,
    PlanVersionPatchRequest,
    PlanVersionSummary,
    ProgressResponse,
    ScheduleConflict,
    SourceRef,
    StudyTask,
    TaskDiff,
    TaskProgressRequest,
    TaskProgressResponse,
    TaskTiming,
    UnscheduledStudyTask,
)
from app.domain.assessments import percentage
from app.domain.contract_types import ExecutionState, JsonDetails, PlanDraftStatus, PlanMode
from app.domain.scheduling import schedule_tasks, validate_schedule
from app.domain.scheduling.constraints import ceil_minute
from app.domain.scheduling.schemas import (
    Placement,
    ScheduleCourse,
    ScheduleInput,
    ScheduleResult,
    ScheduleTask,
)
from app.infrastructure.db.models.availability import AvailabilityRow
from app.infrastructure.db.models.job import JobRow
from app.infrastructure.db.models.material import MaterialRow
from app.infrastructure.db.models.model_consent import ModelConsentRow
from app.infrastructure.db.models.plan import (
    PlanChatMessageRow,
    PlanDraftRow,
    PlanJobRow,
    PlanTaskProgressRow,
    PlanVersionRow,
)
from app.infrastructure.db.models.preferences import PreferencesRow
from app.infrastructure.db.models.user import UserRow
from app.infrastructure.db.repositories.account_sessions import (
    check_csrf,
    lock_account_for_session,
    lock_active_session,
    refresh_idle_expiration,
)
from app.infrastructure.db.repositories.assessments import _fingerprint, _replay, _save_replay
from app.infrastructure.db.repositories.materials import _canonical_uuid
from app.infrastructure.plan_chat_router import LlmPlanChatRouter

from .plan_data import (
    Scope,
    active_version,
    build_planning_snapshot,
    completion_history,
    exam_courses,
    load_scope,
    planning_now,
    require_plan_consent,
    schedule_input,
    stored_tasks,
    task_progress,
    timestamp,
    timing,
    with_rhythm,
)


def _fingerprint_payload(payload: ApiRequest) -> bytes:
    return _fingerprint(payload.model_dump(mode="json", exclude={"idempotency_key"}))


def _decode(row: PlanDraftRow) -> tuple[ScheduleInput, ScheduleResult]:
    return (
        ScheduleInput.model_validate_json(dumps(row.schedule_input)),
        ScheduleResult.model_validate_json(dumps(row.schedule_result)),
    )


def _stale(row: PlanDraftRow, user: UserRow, current: PlanVersionRow | None) -> bool:
    return row.input_revision != user.input_revision or row.base_version_id != (
        current.id if current else None
    )


def _draft_summary(
    row: PlanDraftRow,
    user: UserRow,
    current: PlanVersionRow | None,
    now: datetime,
) -> PlanDraftSummary:
    stale = row.status == "draft" and _stale(row, user, current)
    feasible = row.schedule_result["feasibility"] == "feasible"
    expired = any(
        datetime.fromisoformat(slot["start_at"]) < ceil_minute(now)
        for slot in row.schedule_result["scheduled_tasks"]
    )
    return PlanDraftSummary(
        name=row.name if row.name is not None else MISSING,
        user_instruction=row.user_instruction if row.user_instruction is not None else MISSING,
        strategy_summary=row.strategy_summary if row.strategy_summary is not None else MISSING,
        thinking_steps=row.thinking_steps if row.thinking_steps else MISSING,
        draft_id=row.id,
        mode=row.mode,
        revision=row.revision,
        input_revision=row.input_revision,
        base_plan_version_id=row.base_version_id,
        status=row.status,
        feasibility=row.schedule_result["feasibility"],
        can_confirm=row.status == "draft" and not stale and feasible and not expired,
        stale=stale,
        course_ids=row.course_ids,
        created_at=timestamp(row.created_at),
    )


def _task_dto(
    task: ScheduleTask,
    slot: Placement,
    sources: list[SourceRef],
    progress: PlanTaskProgressRow | None,
) -> StudyTask:
    return StudyTask(
        **task.model_dump(exclude={"mastery_score", "blocked_reason"}),
        start_at=slot.start_at,
        end_at=slot.end_at,
        source_refs=sources,
        status=progress.status if progress else "not_started",
        remaining_minutes=task.estimated_minutes,
        progress_revision=progress.revision if progress else 1,
        overdue=False,
        execution_state="valid",
        execution_reasons=[],
    )


def _placed_tasks(
    row: PlanDraftRow,
    data: ScheduleInput,
    result: ScheduleResult,
    progress: dict[str, PlanTaskProgressRow],
) -> list[StudyTask]:
    candidates = {item.task_key: item for item in data.tasks}
    return [
        _task_dto(
            candidates[slot.task_key],
            slot,
            [SourceRef.model_validate(value) for value in row.source_refs.get(slot.task_key, ())],
            progress.get(slot.task_key),
        )
        for slot in result.scheduled_tasks
    ]


def _diff(
    tasks: list[StudyTask],
    unscheduled: list[UnscheduledStudyTask],
    base: PlanVersionRow | None,
    completed: set[str],
) -> list[TaskDiff]:
    before = {task.task_key: task for task in stored_tasks(base) if task.task_key not in completed}
    after = {task.task_key: task for task in tasks}
    rejected = {task.task_key: task.reason for task in unscheduled}

    def when(task: StudyTask | None) -> TaskTiming | None:
        return (
            None
            if task is None
            else TaskTiming(
                start_at=task.start_at,
                end_at=task.end_at,
                estimated_minutes=task.estimated_minutes,
            )
        )

    diff = []
    for key in sorted(before.keys() | after.keys() | rejected.keys()):
        old, new = before.get(key), after.get(key)
        if key in rejected:
            change, reason = "unscheduled", rejected[key]
        elif old is None:
            change, reason = "added", "加入复习计划。"
        elif new is None:
            change, reason = "removed", "任务已退出本次复习范围。"
        elif old.start_at != new.start_at or old.end_at != new.end_at:
            change, reason = "rescheduled", "任务的安排时段已更新。"
        elif any(
            getattr(old, field) != getattr(new, field)
            for field in (
                "estimated_minutes",
                "priority",
                "fixed_start_at",
                "dependency_task_keys",
                "title",
                "reason",
            )
        ):
            change, reason = "updated", "任务属性已更新。"
        else:
            change, reason = "unchanged", "任务安排保持原样。"
        diff.append(
            TaskDiff(task_key=key, change=change, before=when(old), after=when(new), reason=reason)
        )
    return diff


def _source_snapshot(scope: Scope, data: ScheduleInput) -> dict[str, list[JsonDetails]]:
    return {
        item.task_key: [
            ref.model_dump(mode="json")
            for ref in scope.source_refs(item.knowledge_point_ids)
            if ref.valid
        ]
        for item in data.tasks
    }


def new_draft(
    user_id: str,
    mode: PlanMode,
    course_ids: list[str],
    input_revision: int,
    base_id: str | None,
    data: ScheduleInput,
    result: ScheduleResult,
    scope: Scope,
    now: datetime,
    *,
    job_id: str | None = None,
    name: str | None = None,
    user_instruction: str | None = None,
    strategy_summary: str | None = None,
    thinking_steps: list[str] | None = None,
) -> PlanDraftRow:
    return PlanDraftRow(
        id=str(uuid4()),
        user_id=user_id,
        job_id=job_id,
        mode=mode,
        course_ids=course_ids,
        base_version_id=base_id,
        input_revision=input_revision,
        revision=1,
        status="draft",
        created_at=timestamp(now),
        schedule_input=data.model_dump(mode="json"),
        schedule_result=result.model_dump(mode="json"),
        source_refs=_source_snapshot(scope, data),
        name=name,
        user_instruction=user_instruction,
        strategy_summary=strategy_summary,
        thinking_steps=thinking_steps,
    )


def plan_version_summary(row: PlanVersionRow) -> PlanVersionSummary:
    return PlanVersionSummary(
        name=row.name if row.name is not None else MISSING,
        user_instruction=row.user_instruction if row.user_instruction is not None else MISSING,
        strategy_summary=row.strategy_summary if row.strategy_summary is not None else MISSING,
        thinking_steps=row.thinking_steps if row.thinking_steps else MISSING,
        id=row.id,
        status=row.status,
        version_number=row.version_number,
        course_ids=row.course_ids,
        base_plan_version_id=row.base_version_id,
        confirmed_at=timestamp(row.confirmed_at),
    )


def _updated_refs(task: StudyTask, scope: Scope) -> list[SourceRef]:
    valid = {ref.chunk_id for ref in scope.source_refs(task.knowledge_point_ids) if ref.valid}
    return [ref.model_copy(update={"valid": ref.chunk_id in valid}) for ref in task.source_refs]


def _progress_view(task: StudyTask, progress: PlanTaskProgressRow | None) -> StudyTask:
    if progress is None:
        return task
    return task.model_copy(
        update={
            "status": progress.status,
            "remaining_minutes": progress.remaining_minutes,
            "progress_revision": progress.revision,
        }
    )


def course_progress(scope: Scope, tasks: list[StudyTask]) -> list[CourseProgress]:
    tasks_by_course: dict[str, list[StudyTask]] = defaultdict(list)
    for task in tasks:
        tasks_by_course[task.course_id].append(task)
    items = []
    for course in scope.ordered_courses():
        course_tasks = tasks_by_course[course.id]
        points = [point for point in scope.points.values() if point.course_id == course.id]
        scores = [scope.mastery[point.id] for point in points if point.id in scope.mastery]
        measured = [score.measured_score for score in scores if score.measured_score is not None]
        self_assessed = [
            score.self_assessment for score in scores if score.self_assessment is not None
        ]
        done = [task for task in course_tasks if task.status == "completed"]
        required = sum(task.required for task in course_tasks)
        required_done = sum(task.required for task in done)
        items.append(
            CourseProgress(
                course_id=course.id,
                required_task_count=required,
                completed_required_task_count=required_done,
                completion_percent=percentage(required_done, required),
                scheduled_minutes=sum(task.estimated_minutes for task in course_tasks),
                remaining_minutes=sum(task.remaining_minutes for task in course_tasks),
                completed_task_minutes=sum(task.estimated_minutes for task in done),
                measured_knowledge_point_count=len(measured),
                total_knowledge_point_count=len(points),
                mean_measured_score=round(mean(measured), 2) if measured else None,
                self_assessed_knowledge_point_count=len(self_assessed),
                mean_self_assessment=round(mean(self_assessed), 2) if self_assessed else None,
                exam_at=course.exam_at,
            )
        )
    return items


async def current_plan_tasks(
    database: AsyncSession,
    row: PlanVersionRow,
    progress: dict[str, PlanTaskProgressRow],
    scope: Scope,
    now: datetime,
) -> list[StudyTask]:
    tasks = []
    for snapshot in stored_tasks(row):
        record = progress.get(snapshot.task_key)
        task = _progress_view(snapshot, record)
        # Completed at publication means the completion belongs to an older plan.
        if record and record.status == "completed" and snapshot.status != "completed":
            previous = record.prior_in_progress_minutes
            task.undo_completion = CompletionUndo(
                status="in_progress" if previous is not None else "not_started",
                remaining_minutes=previous if previous is not None else task.estimated_minutes,
            )
        tasks.append(task)
    pending = [task for task in tasks if task.status != "completed"]
    completed = completion_history(tasks, progress)
    completed_keys = {task.task_key for task in completed}
    by_key = {task.task_key: task for task in pending}
    states: dict[str, ExecutionState] = {}
    reasons: dict[str, set[str]] = defaultdict(set)
    candidates: dict[str, StudyTask] = {}
    refs = {task.task_key: _updated_refs(task, scope) for task in tasks}
    for task in pending:
        key = task.task_key
        course = scope.courses.get(task.course_id)
        states[key] = "valid"
        if course is None:
            states[key] = "unavailable"
            reasons[key].add("COURSE_UNAVAILABLE")
        elif (
            task.source_refs
            and not any(ref.valid for ref in refs[key])
            or not all(
                scope.source_available(point, task.kind) for point in task.knowledge_point_ids
            )
        ):
            states[key] = "unavailable"
            reasons[key].add("SOURCE_UNAVAILABLE")
        if course is not None and course.exam_at is not None:
            candidates[key] = task
        elif course is not None:
            reasons[key].add("EXAM_DEADLINE")
        if task.end_at <= now:
            reasons[key].add("OVERDUE")
    if candidates:
        course_ids = {task.course_id for task in candidates.values()}
        courses = [
            ScheduleCourse(
                course_id=key,
                exam_at=scope.courses[key].exam_at,
                priority=scope.courses[key].priority,
            )
            for key in sorted(course_ids)
        ]
        first = min(task.start_at for task in candidates.values())
        time = await timing(
            database,
            row.user_id,
            now,
            max(task.end_at for task in candidates.values()),
            from_at=first,
        )
        allowed = candidates.keys() | completed_keys
        normalized = [
            ScheduleTask(
                **task.model_dump(
                    include={
                        "task_key",
                        "course_id",
                        "knowledge_point_ids",
                        "title",
                        "kind",
                        "reason",
                        "required",
                        "estimated_minutes",
                        "priority",
                        "fixed_start_at",
                    },
                    by_alias=False,
                ),
                mastery_score=None,
                blocked_reason=None,
                dependency_task_keys=[key for key in task.dependency_task_keys if key in allowed],
            )
            for task in candidates.values()
        ]
        validation = validate_schedule(
            schedule_input(courses, time, first, normalized, completed),
            [
                Placement(task_key=task.task_key, start_at=task.start_at, end_at=task.end_at)
                for task in candidates.values()
            ],
        )
        for violation in validation.violations:
            keys = violation.task_keys
            if violation.code == "DEPENDENCY_UNMET":
                keys = [
                    key
                    for key in keys
                    if key in by_key and set(by_key[key].dependency_task_keys).intersection(keys)
                ]
            for key in keys:
                if key in states:
                    reasons[key].add(violation.code)
    # Propagate invalid prerequisites through the already published graph.
    pending_by_start = sorted(pending, key=lambda task: (task.start_at, task.task_key))
    for task in pending_by_start:
        key = task.task_key
        if any(
            predecessor not in completed_keys
            and (predecessor not in states or states[predecessor] != "valid")
            for predecessor in task.dependency_task_keys
        ):
            reasons[key].add("DEPENDENCY_UNMET")
        if states[key] == "valid" and reasons[key]:
            states[key] = "needs_adjustment"
    return [
        task.model_copy(
            update={
                "source_refs": refs[task.task_key],
                "overdue": task.status != "completed" and task.end_at <= now,
                "execution_state": states.get(task.task_key, "valid"),
                "execution_reasons": sorted(reasons[task.task_key]),
            }
        )
        for task in tasks
    ]


class PostgresPlans:
    def __init__(
        self,
        sessions: async_sessionmaker,
        chat_router: LlmPlanChatRouter | None = None,
    ) -> None:
        self.sessions = sessions
        self.chat_router = chat_router

    @asynccontextmanager
    async def _account(
        self,
        token_hash: bytes,
        write: PlanWrite | None = None,
    ) -> AsyncIterator[tuple[AsyncSession, UserRow, datetime]]:
        try:
            async with self.sessions.begin() as database:
                user = await lock_account_for_session(database, token_hash)
                session, now = await lock_active_session(database, token_hash)
                if write is not None:
                    check_csrf(session, write.csrf)
                yield database, user, now
                refresh_idle_expiration(session, now)
        except (InterfaceError, OperationalError):
            raise ContractError("SERVICE_UNAVAILABLE", "数据库暂不可用。", True) from None

    @staticmethod
    async def _owned_draft(database: AsyncSession, user_id: str, draft_id: str) -> PlanDraftRow:
        row = await database.get(PlanDraftRow, draft_id) if _canonical_uuid(draft_id) else None
        if row is None or row.user_id != user_id:
            raise ContractError("NOT_FOUND", "计划草案不存在。")
        return row

    @staticmethod
    async def _owned_version(
        database: AsyncSession, user_id: str, version_id: str
    ) -> PlanVersionRow:
        row = (
            await database.get(PlanVersionRow, version_id) if _canonical_uuid(version_id) else None
        )
        if row is None or row.user_id != user_id:
            raise ContractError("NOT_FOUND", "计划版本不存在。")
        return row

    @staticmethod
    def _draft_writable(
        row: PlanDraftRow,
        revision: int,
        user: UserRow,
        current: PlanVersionRow | None,
        *,
        reject: bool = False,
    ) -> None:
        if row.revision != revision:
            raise ContractError(
                "VERSION_CONFLICT",
                "草案修订已变化。",
                details={
                    "expectedRevision": revision,
                    "currentRevision": row.revision,
                },
            )
        if row.status != "draft":
            raise ContractError("INVALID_STATE", "该草案已处理。")
        if not reject and _stale(row, user, current):
            raise ContractError(
                "STALE_DRAFT",
                "规划输入已变化，请重新生成。",
                details={
                    "draftId": row.id,
                    "expectedInputRevision": row.input_revision,
                    "currentInputRevision": user.input_revision,
                },
            )

    async def _draft_view(
        self,
        database: AsyncSession,
        row: PlanDraftRow,
        user: UserRow,
        current: PlanVersionRow | None,
        now: datetime,
    ) -> PlanDraft:
        data, result = _decode(row)
        candidates = {task.task_key: task for task in data.tasks}
        base = (
            await self._owned_version(database, user.id, row.base_version_id)
            if row.base_version_id
            else None
        )
        progress = await task_progress(database, user.id)
        tasks = _placed_tasks(row, data, result, progress)
        if row.status == "confirmed":
            # The preview is a snapshot, including the progress used at publication.
            version = await database.scalar(
                select(PlanVersionRow).where(PlanVersionRow.draft_id == row.id)
            )
            published = {task.task_key: task for task in stored_tasks(version)}
            tasks = [published.get(task.task_key, task) for task in tasks]
        unscheduled = [
            UnscheduledStudyTask(
                **candidates[item.task_key].model_dump(
                    include={
                        "task_key",
                        "course_id",
                        "knowledge_point_ids",
                        "title",
                        "required",
                        "estimated_minutes",
                    }
                ),
                reason_code=item.reason_code,
                reason=item.reason,
            )
            for item in result.unscheduled_tasks
        ]
        summary = _draft_summary(row, user, current, now)
        if summary.stale or row.status == "confirmed":
            scope = await load_scope(database, user.id, row.course_ids)
            tasks = [
                task.model_copy(update={"source_refs": _updated_refs(task, scope)})
                for task in tasks
            ]
        return PlanDraft(
            **summary.model_dump(by_alias=False),
            tasks=tasks,
            unscheduled_tasks=unscheduled,
            conflicts=[ScheduleConflict(**item.model_dump()) for item in result.violations],
            gap_minutes=result.gap_minutes,
            diff=_diff(tasks, unscheduled, base, {task.task_key for task in data.completed_tasks}),
        )

    async def create(self, auth: PlanWrite, payload: PlanCreateRequest) -> JobReceipt | PlanDraft:
        path, key = "/api/plan-drafts", payload.idempotency_key
        fingerprint = _fingerprint_payload(payload)
        async with self._account(auth.token_hash, auth) as (database, user, now):
            scope = await load_scope(database, user.id, payload.course_ids)
            if set(scope.courses) != set(payload.course_ids):
                raise ContractError("NOT_FOUND", "所选课程不存在。")
            response_type = PlanDraft if payload.mode == "manual_adjustment" else JobReceipt
            previous = await _replay(
                database, user.id, "POST", path, key, fingerprint, response_type
            )
            if previous is not None:
                return previous
            current = await active_version(database, user.id)
            if payload.base_plan_version_id != (current.id if current else None):
                raise ContractError("VERSION_CONFLICT", "请求的基准计划已变化。")
            progress = await task_progress(database, user.id)
            scope_mode = (
                payload.scope_mode
                if payload.mode == "replan" and payload.scope_mode is not MISSING
                else "continue"
            )
            plan_name = payload.plan_name if payload.plan_name is not MISSING else None
            if current is not None and scope_mode != "fresh":
                old_scope = await load_scope(database, user.id, current.course_ids)
                needed = {
                    task.course_id
                    for task in stored_tasks(current)
                    if (task.required or payload.mode == "manual_adjustment")
                    and progress[task.task_key].status != "completed"
                    and task.course_id in old_scope.courses
                    and (
                        old_scope.courses[task.course_id].exam_at is None
                        or old_scope.courses[task.course_id].exam_at > now
                    )
                    and all(
                        old_scope.points.get(point) is not None and old_scope.points[point].included
                        for point in task.knowledge_point_ids
                    )
                }
                if not needed <= scope.courses.keys():
                    raise ContractError(
                        "INVALID_INPUT",
                        "当前处于「延续重排」模式，所选课程必须覆盖原方案尚未完成任务的课程；"
                        "若只想为当前所选课程单独排程，请将底部开关切为「新方案」。",
                    )
            courses = exam_courses(scope, payload.course_ids, now)
            last_exam = max(course.exam_at for course in courses)
            time = await timing(database, user.id, now, last_exam)
            if time.planning_start > last_exam:
                raise ContractError("INVALID_INPUT", "学习起点晚于所选课程的开考时间。")
            if payload.mode == "manual_adjustment":
                previous_tasks = stored_tasks(current)
                strategy = payload.adjustment_scope
                added = set(payload.course_ids) - set(current.course_ids)
                if strategy is not MISSING and (
                    not set(current.course_ids) <= set(payload.course_ids)
                    or bool(added) != (strategy == "insert")
                ):
                    raise ContractError(
                        "INVALID_INPUT", "局部调整须保留原有课程，插入时还需选择新课程。"
                    )
                if (strategy == "insert") != (payload.minutes_per_point is not MISSING):
                    raise ContractError("INVALID_INPUT", "仅插入课程时需要设置单个知识点时长。")
                movable = set()
                if strategy is not MISSING:
                    from zoneinfo import ZoneInfo

                    zone = ZoneInfo(time.timezone)
                    for item in previous_tasks:
                        if progress[item.task_key].status == "completed":
                            continue
                        if not all(
                            scope.source_available(point, item.kind)
                            for point in item.knowledge_point_ids
                        ):
                            raise ContractError(
                                "INVALID_STATE", "原计划有失效资料，请先处理或重新规划全部任务。"
                            )
                        if (strategy == "overdue" and item.end_at <= now) or (
                            strategy == "today"
                            and item.start_at.astimezone(zone).date() == now.astimezone(zone).date()
                        ):
                            movable.add(item.task_key)
                        elif item.start_at < ceil_minute(now):
                            raise ContractError(
                                "INVALID_STATE",
                                "其他任务已有过期或已开始的时段，无法保留原时间。请先处理或重新规划全部任务。",
                            )
                    if strategy != "insert" and not movable:
                        raise ContractError("INVALID_INPUT", "所选范围没有待调整任务。")
                completed = completion_history(previous_tasks, progress)
                tasks = []
                for task in previous_tasks:
                    record = progress[task.task_key]
                    if (
                        record.status == "completed"
                        or task.course_id not in scope.courses
                        or any(
                            point not in scope.points or not scope.points[point].included
                            for point in task.knowledge_point_ids
                        )
                    ):
                        continue
                    retained = (
                        task.start_at
                        if task.start_at >= ceil_minute(now) and task.task_key not in movable
                        else None
                    )
                    tasks.append(
                        ScheduleTask(
                            **task.model_dump(
                                include={
                                    "task_key",
                                    "course_id",
                                    "knowledge_point_ids",
                                    "title",
                                    "kind",
                                    "reason",
                                    "required",
                                    "priority",
                                },
                                by_alias=False,
                            ),
                            estimated_minutes=record.remaining_minutes,
                            mastery_score=None,
                            fixed_start_at=retained,
                            dependency_task_keys=task.dependency_task_keys,
                            blocked_reason=None
                            if all(
                                scope.source_available(point, task.kind)
                                for point in task.knowledge_point_ids
                            )
                            else "SOURCE_UNAVAILABLE",
                        )
                    )
                if strategy == "insert":
                    for course_id in sorted(added):
                        points = [
                            p
                            for p in scope.points.values()
                            if p.course_id == course_id and scope.source_available(p.id, "review")
                        ]
                        if not points or len(points) + len(tasks) > 200:
                            raise ContractError(
                                "INVALID_INPUT",
                                "新课程需有可复习的知识点，且调整后任务总数不得超过 200。",
                            )
                        for point in sorted(points, key=lambda p: p.id):
                            tasks.append(
                                ScheduleTask(
                                    task_key=str(uuid4()),
                                    course_id=course_id,
                                    knowledge_point_ids=[point.id],
                                    title=point.title,
                                    kind="review",
                                    reason="在原计划空闲时段插入新课程知识点",
                                    required=True,
                                    estimated_minutes=payload.minutes_per_point,
                                    priority=scope.courses[course_id].priority,
                                    mastery_score=None,
                                    dependency_task_keys=[],
                                    fixed_start_at=None,
                                    blocked_reason=None,
                                )
                            )
                self._validate_dependencies(tasks, {task.task_key for task in completed})
                data = schedule_input(courses, time, now, tasks, completed)
                settings = await database.get(PreferencesRow, user.id)
                prior = await database.get(PlanDraftRow, current.draft_id)
                old = _decode(prior)[0] if prior else None
                data = with_rhythm(
                    data,
                    scope,
                    settings.preferred_task_minutes if settings else 45,
                    settings.auto_sprint_days if settings else 3,
                    None,
                )
                if old and old.balanced:
                    data = data.model_copy(
                        update={
                            "focus_minutes": data.focus_minutes if old.focus_minutes else 0,
                            "spaced": old.spaced,
                        }
                    )
                row = new_draft(
                    user.id,
                    payload.mode,
                    payload.course_ids,
                    user.input_revision,
                    payload.base_plan_version_id,
                    data,
                    schedule_tasks(data),
                    scope,
                    now,
                    name=plan_name or (current.name if current else None),
                    user_instruction=current.user_instruction if current else None,
                    strategy_summary=current.strategy_summary if current else None,
                    thinking_steps=current.thinking_steps if current else None,
                )
                database.add(row)
                result = await self._draft_view(database, row, user, current, now)
                return await _save_replay(
                    database, user.id, "POST", path, key, fingerprint, result, 201
                )
            await require_plan_consent(
                database, user.id, payload.course_ids, payload.consent_id, now
            )
            preferences = await database.get(PreferencesRow, user.id)
            user_instruction = (
                payload.user_instruction if payload.user_instruction is not MISSING else None
            )
            fresh = payload.mode == "replan" and scope_mode == "fresh"
            snapshot, allowed = build_planning_snapshot(
                user,
                None if fresh else current,
                scope,
                courses,
                time,
                now,
                progress,
                preferred_task_minutes=preferences.preferred_task_minutes if preferences else 45,
                user_instruction=user_instruction,
            )
            if (
                payload.mode == "replan"
                and not fresh
                and not snapshot.remaining_tasks
                and not snapshot.required_knowledge_point_ids
            ):
                raise ContractError(
                    "INVALID_STATE",
                    "当前方案中的任务已全部完成，「延续重排」没有剩余可排任务；"
                    "如需开启新一轮复习或重新制定计划，请将底部开关切为「新方案」。",
                )
            job = JobRow(
                id=str(uuid4()),
                kind="plan_generation" if (payload.mode == "initial" or fresh) else "replan",
                consent_id=payload.consent_id,
                status="pending",
                attempt=0,
                generation=1,
                created_at=now,
                available_at=now,
            )
            database.add(job)
            await database.flush()
            database.add(
                PlanJobRow(
                    job_id=job.id,
                    user_id=user.id,
                    input_revision=user.input_revision,
                    course_ids=payload.course_ids,
                    base_version_id=payload.base_plan_version_id,
                    snapshot=snapshot.model_dump(mode="json"),
                    allowed_new_point_ids=allowed,
                    plan_name=plan_name,
                    user_instruction=user_instruction,
                    scope_mode="fresh" if fresh else None,
                )
            )
            receipt = JobReceipt(job_id=job.id, status="pending", resource_id=None)
            return await _save_replay(
                database, user.id, "POST", path, key, fingerprint, receipt, 202
            )

    @staticmethod
    def _validate_dependencies(tasks: list[ScheduleTask], completed: set[str]) -> None:
        known = {task.task_key for task in tasks} | completed
        if any(set(task.dependency_task_keys) - known for task in tasks):
            raise ContractError("INVALID_INPUT", "保留任务依赖已移除的任务，请先调整复习范围。")

    async def get_draft(self, token_hash: bytes, draft_id: str) -> PlanDraft:
        async with self._account(token_hash) as (database, user, now):
            row = await self._owned_draft(database, user.id, draft_id)
            return await self._draft_view(
                database, row, user, await active_version(database, user.id), now
            )

    async def list_drafts(
        self,
        token_hash: bytes,
        status: PlanDraftStatus | None,
        limit: int,
        offset: int,
    ) -> PlanDraftList:
        async with self._account(token_hash) as (database, user, now):
            filters = [PlanDraftRow.user_id == user.id]
            if status is not None:
                filters.append(PlanDraftRow.status == status)
            rows = await database.scalars(
                select(PlanDraftRow)
                .where(*filters)
                .order_by(PlanDraftRow.created_at.desc(), PlanDraftRow.id.desc())
                .limit(limit)
                .offset(min(offset, 2**63 - 1))
            )
            total = await database.scalar(
                select(func.count()).select_from(PlanDraftRow).where(*filters)
            )
            current = await active_version(database, user.id)
            return PlanDraftList(
                items=[_draft_summary(row, user, current, now) for row in rows], total=total
            )

    async def edit(
        self, auth: PlanWrite, draft_id: str, payload: PlanDraftPatchRequest
    ) -> PlanDraft:
        path, key = f"/api/plan-drafts/{draft_id}", payload.idempotency_key
        fingerprint = _fingerprint_payload(payload)
        async with self._account(auth.token_hash, auth) as (database, user, now):
            row = await self._owned_draft(database, user.id, draft_id)
            previous = await _replay(database, user.id, "PATCH", path, key, fingerprint, PlanDraft)
            if previous is not None:
                return previous
            current = await active_version(database, user.id)
            self._draft_writable(row, payload.revision, user, current)
            data, _ = _decode(row)
            edits = {item.task_key: item for item in payload.task_edits}
            if edits.keys() - {task.task_key for task in data.tasks}:
                raise ContractError("INVALID_INPUT", "修改只能用于本草案中的未完成任务。")
            tasks = [
                task.model_copy(
                    update=edits[task.task_key].model_dump(
                        exclude_unset=True, exclude={"task_key"}, by_alias=False
                    )
                )
                if task.task_key in edits
                else task
                for task in data.tasks
            ]
            data = data.model_copy(update={"tasks": tasks, "now_at": planning_now(now)})
            result = schedule_tasks(data)
            row.revision += 1
            row.schedule_input = data.model_dump(mode="json")
            row.schedule_result = result.model_dump(mode="json")
            view = await self._draft_view(database, row, user, current, now)
            return await _save_replay(database, user.id, "PATCH", path, key, fingerprint, view)

    async def confirm(
        self,
        auth: PlanWrite,
        draft_id: str,
        payload: DraftDecisionRequest,
    ) -> PlanConfirmationResponse:
        path, key = f"/api/plan-drafts/{draft_id}/confirm", payload.idempotency_key
        fingerprint = _fingerprint_payload(payload)
        async with self._account(auth.token_hash, auth) as (database, user, now):
            row = await self._owned_draft(database, user.id, draft_id)
            previous = await _replay(
                database, user.id, "POST", path, key, fingerprint, PlanConfirmationResponse
            )
            if previous is not None:
                return previous
            current = await active_version(database, user.id)
            self._draft_writable(row, payload.revision, user, current)
            data, result = _decode(row)
            scope = await load_scope(database, user.id, row.course_ids)
            if set(scope.courses) != set(row.course_ids) or any(
                course.exam_at is None for course in scope.courses.values()
            ):
                raise ContractError("STALE_DRAFT", "规划课程或考试已变化，请重新生成。")
            courses = [
                ScheduleCourse(
                    course_id=course.id, exam_at=course.exam_at, priority=course.priority
                )
                for course in scope.courses.values()
            ]
            time = await timing(database, user.id, now, max(course.exam_at for course in courses))
            progress = await task_progress(database, user.id)
            old_tasks = stored_tasks(current)
            completed = completion_history(old_tasks, progress)
            refreshed = [
                task.model_copy(
                    update={
                        "blocked_reason": "SOURCE_UNAVAILABLE"
                        if any(
                            not scope.source_available(point, task.kind)
                            for point in task.knowledge_point_ids
                        )
                        or not {
                            ref["chunkId"] for ref in row.source_refs.get(task.task_key, ())
                        }.issubset(
                            {
                                ref.chunk_id
                                for ref in scope.source_refs(task.knowledge_point_ids)
                                if ref.valid
                            }
                        )
                        else task.blocked_reason
                    }
                )
                for task in data.tasks
            ]
            draft_keys = {task.task_key for task in data.tasks}
            old_keys = {task.task_key for task in old_tasks}
            is_fresh_plan = (
                row.mode == "replan"
                and not data.completed_tasks
                and bool(completed)
                and not (draft_keys & old_keys)
            )
            if not is_fresh_plan and {task.task_key for task in completed} != {
                task.task_key for task in data.completed_tasks
            }:
                raise ContractError("STALE_DRAFT", "任务进度已变化，请重新生成。")
            effective_completed = data.completed_tasks if is_fresh_plan else completed
            validation = validate_schedule(
                schedule_input(courses, time, now, refreshed, effective_completed).model_copy(
                    update={"focus_minutes": data.focus_minutes}
                ),
                result.scheduled_tasks,
            )
            if result.feasibility != "feasible" or not validation.valid:
                raise ContractError(
                    "SCHEDULE_CONFLICT",
                    "草案未通过最新排程校验。",
                    details={
                        "violations": [
                            ScheduleConflict(**item.model_dump()).model_dump(mode="json")
                            for item in validation.violations
                        ],
                    },
                )
            published = _placed_tasks(row, data, result, progress)
            for task in published:
                record = progress.get(task.task_key)
                if record is None:
                    record = PlanTaskProgressRow(
                        user_id=user.id,
                        task_key=task.task_key,
                        status="not_started",
                        revision=1,
                        remaining_minutes=task.estimated_minutes,
                        completed_at=None,
                    )
                    database.add(record)
                elif record.remaining_minutes != task.estimated_minutes:
                    record.remaining_minutes = task.estimated_minutes
                    record.revision += 1
                task.progress_revision = record.revision
            done_keys = {task.task_key for task in effective_completed}
            published.extend(
                _progress_view(task, progress.get(task.task_key))
                for task in old_tasks
                if task.task_key in done_keys
            )
            published.sort(key=lambda task: (task.start_at, task.task_key))
            if current is not None:
                current.status = "superseded"
                await database.flush()
            chosen_name = payload.plan_name if payload.plan_name is not MISSING else row.name
            if chosen_name is not None:
                row.name = chosen_name
            max_version_number = await database.scalar(
                select(func.max(PlanVersionRow.version_number)).where(
                    PlanVersionRow.user_id == user.id
                )
            )
            version = PlanVersionRow(
                id=str(uuid4()),
                user_id=user.id,
                draft_id=row.id,
                base_version_id=row.base_version_id,
                version_number=(max_version_number or 0) + 1,
                status="active",
                course_ids=row.course_ids,
                confirmed_at=timestamp(now),
                tasks=[task.model_dump(mode="json") for task in published],
                name=chosen_name,
                user_instruction=row.user_instruction,
                strategy_summary=row.strategy_summary,
                thinking_steps=row.thinking_steps,
            )
            database.add(version)
            await database.flush()
            await self._bind_chat_history_on_confirm(
                database,
                user.id,
                current,
                row,
                version,
                is_fresh_plan=is_fresh_plan,
            )
            row.status = "confirmed"
            row.revision += 1
            user.input_revision += 1
            response = PlanConfirmationResponse(
                plan=PlanVersion(
                    **plan_version_summary(version).model_dump(by_alias=False), tasks=published
                ),
                input_revision=user.input_revision,
            )
            return await _save_replay(database, user.id, "POST", path, key, fingerprint, response)

    async def reject(
        self,
        auth: PlanWrite,
        draft_id: str,
        payload: DraftDecisionRequest,
    ) -> DraftRejectionResponse:
        path, key = f"/api/plan-drafts/{draft_id}/reject", payload.idempotency_key
        fingerprint = _fingerprint_payload(payload)
        async with self._account(auth.token_hash, auth) as (database, user, _now):
            row = await self._owned_draft(database, user.id, draft_id)
            previous = await _replay(
                database, user.id, "POST", path, key, fingerprint, DraftRejectionResponse
            )
            if previous is not None:
                return previous
            current = await active_version(database, user.id)
            self._draft_writable(row, payload.revision, user, current, reject=True)
            row.status = "rejected"
            row.revision += 1
            response = DraftRejectionResponse(
                draft_id=row.id,
                revision=row.revision,
                status="rejected",
                current_plan_version_id=current.id if current else None,
            )
            return await _save_replay(database, user.id, "POST", path, key, fingerprint, response)

    async def _version_view(
        self,
        database: AsyncSession,
        row: PlanVersionRow,
        now: datetime,
    ) -> PlanVersion:
        scope = await load_scope(database, row.user_id)
        if row.status == "active":
            progress = await task_progress(database, row.user_id)
            tasks = await current_plan_tasks(database, row, progress, scope, now)
        else:
            tasks = [
                task.model_copy(update={"source_refs": _updated_refs(task, scope)})
                for task in stored_tasks(row)
            ]
        return PlanVersion(**plan_version_summary(row).model_dump(by_alias=False), tasks=tasks)

    async def current(self, token_hash: bytes) -> CurrentPlanResponse:
        async with self._account(token_hash) as (database, user, now):
            row = await active_version(database, user.id)
            return CurrentPlanResponse(
                plan=None if row is None else await self._version_view(database, row, now)
            )

    async def list_versions(self, token_hash: bytes, limit: int, offset: int) -> PlanVersionList:
        async with self._account(token_hash) as (database, user, _now):
            owned = PlanVersionRow.user_id == user.id
            rows = await database.scalars(
                select(PlanVersionRow)
                .where(owned)
                .order_by(PlanVersionRow.version_number.desc())
                .limit(limit)
                .offset(min(offset, 2**63 - 1))
            )
            total = await database.scalar(
                select(func.count()).select_from(PlanVersionRow).where(owned)
            )
            return PlanVersionList(items=[plan_version_summary(row) for row in rows], total=total)

    async def get_version(self, token_hash: bytes, version_id: str) -> PlanVersion:
        async with self._account(token_hash) as (database, user, now):
            row = await self._owned_version(database, user.id, version_id)
            return await self._version_view(database, row, now)

    async def rename_version(
        self, auth: PlanWrite, version_id: str, payload: PlanVersionPatchRequest
    ) -> PlanVersionSummary:
        async with self._account(auth.token_hash, auth) as (database, user, _now):
            row = await self._owned_version(database, user.id, version_id)
            row.name = payload.name
            return plan_version_summary(row)

    async def activate_version(
        self, auth: PlanWrite, version_id: str, payload: PlanVersionActivateRequest
    ) -> PlanConfirmationResponse:
        path, key = f"/api/plans/versions/{version_id}/activate", payload.idempotency_key
        fingerprint = _fingerprint_payload(payload)
        async with self._account(auth.token_hash, auth) as (database, user, now):
            target = await self._owned_version(database, user.id, version_id)
            previous = await _replay(
                database, user.id, "POST", path, key, fingerprint, PlanConfirmationResponse
            )
            if previous is not None:
                return previous
            current = await active_version(database, user.id)
            if payload.plan_name is not MISSING:
                target.name = payload.plan_name
            if current is None or current.id != target.id:
                if current is not None:
                    current.status = "superseded"
                    await database.flush()
                target.status = "active"
                user.input_revision += 1
                progress = await task_progress(database, user.id)
                for task in stored_tasks(target):
                    if task.task_key not in progress:
                        completed_at = timestamp(now) if task.status == "completed" else None
                        remaining = (
                            0
                            if task.status == "completed"
                            else max(1, min(1440, task.remaining_minutes or task.estimated_minutes))
                        )
                        database.add(
                            PlanTaskProgressRow(
                                user_id=user.id,
                                task_key=task.task_key,
                                status=task.status,
                                revision=task.progress_revision,
                                remaining_minutes=remaining,
                                completed_at=completed_at,
                            )
                        )
                await database.flush()
            plan = await self._version_view(database, target, now)
            response = PlanConfirmationResponse(plan=plan, input_revision=user.input_revision)
            return await _save_replay(database, user.id, "POST", path, key, fingerprint, response)

    async def update_progress(
        self,
        auth: PlanWrite,
        task_key: str,
        payload: TaskProgressRequest,
    ) -> TaskProgressResponse:
        path, key = f"/api/plans/current/tasks/{task_key}/progress", payload.idempotency_key
        fingerprint = _fingerprint_payload(payload)
        async with self._account(auth.token_hash, auth) as (database, user, now):
            await self._owned_version(database, user.id, payload.plan_version_id)
            previous = await _replay(
                database, user.id, "PATCH", path, key, fingerprint, TaskProgressResponse
            )
            if previous is not None:
                return previous
            current = await active_version(database, user.id)
            if current is None or current.id != payload.plan_version_id:
                raise ContractError("VERSION_CONFLICT", "当前计划已更新。")
            progress = await task_progress(database, user.id)
            scope = await load_scope(database, user.id, current.course_ids)
            tasks = await current_plan_tasks(database, current, progress, scope, now)
            task = next((item for item in tasks if item.task_key == task_key), None)
            if task is None:
                raise ContractError("NOT_FOUND", "当前计划中不存在该任务。")
            record = progress[task_key]
            if record.revision != payload.progress_revision:
                raise ContractError(
                    "VERSION_CONFLICT",
                    "任务进度已更新。",
                    details={
                        "expectedRevision": payload.progress_revision,
                        "currentRevision": record.revision,
                    },
                )
            if record.status == "completed" and payload.status != "completed":
                undo = task.undo_completion
                if undo is MISSING:
                    raise ContractError("INVALID_STATE", "历史计划结转的完成记录只读。")
                if (payload.status, payload.remaining_minutes) != (
                    undo.status,
                    undo.remaining_minutes,
                ):
                    raise ContractError("INVALID_INPUT", "撤销完成时请恢复勾选前的任务进度。")
            if (
                record.status != "completed"
                and task.execution_state != "valid"
                and not (
                    task.execution_state == "needs_adjustment"
                    and task.execution_reasons
                    and set(task.execution_reasons)
                    <= {
                        "OVERDUE",
                        "TASK_OVERLAP",
                        "BUSY_OVERLAP",
                        "OUTSIDE_AVAILABILITY",
                        "DAILY_LIMIT_EXCEEDED",
                        "FIXED_SLOT_CONFLICT",
                    }
                )
                and payload.status != "not_started"
            ):
                raise ContractError("INVALID_STATE", "请先处理任务的排期或资料冲突。")
            if (
                payload.status == "not_started"
                and payload.remaining_minutes != task.estimated_minutes
            ):
                raise ContractError("INVALID_INPUT", "未开始任务的剩余时长应等于预计时长。")
            changed = (record.status, record.remaining_minutes) != (
                payload.status,
                payload.remaining_minutes,
            )
            if changed:
                record.prior_in_progress_minutes = (
                    record.remaining_minutes
                    if payload.status == "completed" and record.status == "in_progress"
                    else None
                )
                record.status = payload.status
                record.remaining_minutes = payload.remaining_minutes
                record.revision += 1
                user.input_revision += 1
                record.completed_at = timestamp(now) if payload.status == "completed" else None
                # Restoring a task may expose new schedule or source conflicts.
                refreshed = await current_plan_tasks(database, current, progress, scope, now)
                task = next(item for item in refreshed if item.task_key == task_key)
            response = TaskProgressResponse(
                task=task,
                input_revision=user.input_revision,
                plan_impact=PlanImpact(
                    review_suggested=changed,
                    affected_task_keys=[task_key] if changed else [],
                    reasons=["TASK_PROGRESS_CHANGED"] if changed else [],
                ),
            )
            return await _save_replay(database, user.id, "PATCH", path, key, fingerprint, response)

    async def progress(self, token_hash: bytes, course_id: str | None) -> ProgressResponse:
        async with self._account(token_hash) as (database, user, _now):
            scope = await load_scope(
                database, user.id, [course_id] if course_id is not None else None
            )
            if course_id is not None and course_id not in scope.courses:
                raise ContractError("NOT_FOUND", "课程不存在。")
            current = await active_version(database, user.id)
            progress = await task_progress(database, user.id)
            tasks = [
                _progress_view(task, progress.get(task.task_key)) for task in stored_tasks(current)
            ]
            items = course_progress(scope, tasks)
            return ProgressResponse(items=items, total=len(items))

    async def route_chat(
        self, auth: PlanWrite, payload: PlanChatRouteRequest
    ) -> PlanChatRouteResponse:
        async with self._account(auth.token_hash, auth) as (database, user, now):
            scope = await load_scope(database, user.id, payload.course_ids)
            if set(scope.courses) != set(payload.course_ids):
                raise ContractError("NOT_FOUND", "所选课程不存在。")

            material_rows = (
                await database.scalars(
                    select(MaterialRow)
                    .where(
                        MaterialRow.user_id == user.id,
                        MaterialRow.course_id.in_(payload.course_ids),
                        MaterialRow.deleted_at.is_(None),
                        MaterialRow.status == "ready",
                    )
                    .order_by(MaterialRow.created_at)
                )
            ).all()
            materials_by_course: dict[str, list[MaterialFact]] = defaultdict(list)
            for mat in material_rows:
                materials_by_course[mat.course_id].append(
                    MaterialFact(file_name=mat.file_name, page_count=mat.page_count)
                )

            chapters_by_course: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
            included_by_course: dict[str, int] = defaultdict(int)
            total_by_course: dict[str, int] = defaultdict(int)
            for point in scope.points.values():
                total_by_course[point.course_id] += 1
                if point.included:
                    included_by_course[point.course_id] += 1
                    chapter_label = point.chapter.strip() if point.chapter else "未分章"
                    chapters_by_course[point.course_id][chapter_label] += 1

            course_facts: list[CourseChatFact] = []
            for cid in payload.course_ids:
                course = scope.courses[cid]
                if course.exam_at is None:
                    exam_label = "未设考期"
                elif course.exam_at <= now:
                    exam_label = "考试已结束"
                else:
                    days = max(1, int((course.exam_at - now).total_seconds() // 86400) + 1)
                    exam_label = f"{days} 天后考试"
                chapters = tuple(
                    ChapterFact(chapter=name, point_count=cnt)
                    for name, cnt in chapters_by_course[cid].items()
                )
                course_facts.append(
                    CourseChatFact(
                        course_id=cid,
                        name=course.name,
                        exam_label=exam_label,
                        materials=tuple(materials_by_course[cid]),
                        chapters=chapters,
                        included_points=included_by_course[cid],
                        total_points=total_by_course[cid],
                    )
                )

            current = await active_version(database, user.id)
            progress_map = await task_progress(database, user.id) if current else {}
            current_tasks = stored_tasks(current) if current else []
            completed_count = sum(
                1
                for task in current_tasks
                if progress_map.get(task.task_key) is not None
                and progress_map[task.task_key].status == "completed"
            )
            overdue_count = sum(
                1
                for task in current_tasks
                if task.end_at <= now
                and (
                    progress_map.get(task.task_key) is None
                    or progress_map[task.task_key].status != "completed"
                )
            )
            remaining_minutes = sum(
                (
                    progress_map[task.task_key].remaining_minutes
                    if progress_map.get(task.task_key) is not None
                    else task.estimated_minutes
                )
                for task in current_tasks
                if progress_map.get(task.task_key) is None
                or progress_map[task.task_key].status != "completed"
            )

            avail_row = await database.get(AvailabilityRow, user.id)
            weekly_minutes = 0
            if avail_row is not None:
                for slot in avail_row.weekly_slots:
                    if isinstance(slot, dict):
                        start_s, end_s = str(slot.get("start", "")), str(slot.get("end", ""))
                        if ":" in start_s and ":" in end_s:
                            sh, sm = (int(p) for p in start_s.split(":")[:2])
                            eh, em = (int(p) for p in end_s.split(":")[:2])
                            weekly_minutes += max(0, (eh * 60 + em) - (sh * 60 + sm))

            consents = (
                await database.scalars(
                    select(ModelConsentRow).where(
                        ModelConsentRow.user_id == user.id,
                        ModelConsentRow.purpose.in_(("plan_generation", "ai_learning_v1")),
                        ModelConsentRow.revoked_at.is_(None),
                        ModelConsentRow.expires_at > now,
                    )
                )
            ).all()
            allow_llm = any(c.covers("plan_generation", payload.course_ids) for c in consents)

            facts = PlanChatFacts(
                courses=tuple(course_facts),
                has_active_plan=current is not None,
                active_plan_name=current.name if current is not None else None,
                active_task_count=len(current_tasks),
                completed_task_count=completed_count,
                overdue_task_count=overdue_count,
                remaining_minutes=remaining_minutes,
                weekly_available_hours=round(weekly_minutes / 60, 1),
            )

        if self.chat_router is not None:
            decision, routed_by = await self.chat_router.classify(
                payload.message, facts, allow_llm=allow_llm
            )
        else:
            decision, routed_by = fallback_classify_intent(payload.message, facts), "fallback"

        reply: str | None = None
        suggested_action: SuggestedAction = "none"
        if decision.intent == "plan_inspect":
            reply, suggested_action = build_plan_inspect_reply(payload.message, facts)
        elif decision.intent == "chitchat":
            reply = decision.reply or build_chitchat_reply(facts)
            suggested_action = (
                "generate_plan"
                if any(kw in payload.message for kw in ("建议", "二轮", "复习策略", "怎么复习"))
                else "none"
            )

        return PlanChatRouteResponse(
            intent=decision.intent,
            confidence=decision.confidence,
            reason=decision.reason,
            target_course_id=decision.target_course_id,
            reply=reply,
            suggested_action=suggested_action,
            routed_by=routed_by,
        )

    @staticmethod
    def _chat_thread_key(plan_version_id: str | None) -> str:
        return f"version:{plan_version_id}" if plan_version_id is not None else "workspace"

    @staticmethod
    def _chat_message_dto(row: PlanChatMessageRow) -> PlanChatMessage:
        meta = dict(row.meta) if isinstance(row.meta, dict) else {}
        elapsed = meta.get("elapsedSeconds")
        if isinstance(elapsed, int):
            meta["elapsedSeconds"] = float(elapsed)
        return PlanChatMessage.model_validate(
            {
                **meta,
                "id": row.id,
                "clientTurnId": row.client_turn_id,
                "planVersionId": row.plan_version_id,
                "role": row.role,
                "content": row.content,
                "createdAt": timestamp(row.created_at),
            }
        )

    async def _bind_chat_history_on_confirm(
        self,
        database: AsyncSession,
        user_id: str,
        current: PlanVersionRow | None,
        draft: PlanDraftRow,
        version: PlanVersionRow,
        *,
        is_fresh_plan: bool,
    ) -> None:
        target_key = self._chat_thread_key(version.id)
        workspace_rows = (
            await database.scalars(
                select(PlanChatMessageRow)
                .where(
                    PlanChatMessageRow.user_id == user_id,
                    PlanChatMessageRow.thread_key == "workspace",
                )
                .order_by(PlanChatMessageRow.seq.asc(), PlanChatMessageRow.created_at.asc())
            )
        ).all()
        workspace_owns_draft = any(
            isinstance(msg.meta, dict) and msg.meta.get("draftId") == draft.id
            for msg in workspace_rows
        )
        if workspace_rows and (current is None or workspace_owns_draft):
            for idx, msg in enumerate(workspace_rows, start=1):
                msg.thread_key = target_key
                msg.plan_version_id = version.id
                msg.seq = idx
            return

        if current is None:
            return

        current_key = self._chat_thread_key(current.id)
        current_rows = (
            await database.scalars(
                select(PlanChatMessageRow)
                .where(
                    PlanChatMessageRow.user_id == user_id,
                    PlanChatMessageRow.thread_key == current_key,
                )
                .order_by(PlanChatMessageRow.seq.asc(), PlanChatMessageRow.created_at.asc())
            )
        ).all()
        if not current_rows:
            return

        draft_idx = next(
            (
                idx
                for idx, msg in enumerate(current_rows)
                if isinstance(msg.meta, dict) and msg.meta.get("draftId") == draft.id
            ),
            None,
        )
        if draft_idx is not None:
            exchange_start = (
                draft_idx - 1
                if draft_idx > 0 and current_rows[draft_idx - 1].role == "user"
                else draft_idx
            )
            start_meta = (
                current_rows[exchange_start].meta
                if isinstance(current_rows[exchange_start].meta, dict)
                else {}
            )
            fresh_exchange = is_fresh_plan or start_meta.get("scopeMode") == "fresh"
            next_seq = 1
            if not fresh_exchange:
                prior = current_rows[:exchange_start][-60:]
                for msg in prior:
                    database.add(
                        PlanChatMessageRow(
                            id=str(uuid4()),
                            user_id=user_id,
                            thread_key=target_key,
                            plan_version_id=version.id,
                            client_turn_id=msg.client_turn_id,
                            role=msg.role,
                            content=msg.content,
                            meta=dict(msg.meta) if isinstance(msg.meta, dict) else {},
                            seq=next_seq,
                            created_at=msg.created_at,
                        )
                    )
                    next_seq += 1
            for msg in current_rows[exchange_start:]:
                msg.thread_key = target_key
                msg.plan_version_id = version.id
                msg.seq = next_seq
                next_seq += 1
            return

        if draft.mode == "manual_adjustment":
            for idx, msg in enumerate(current_rows[-60:], start=1):
                database.add(
                    PlanChatMessageRow(
                        id=str(uuid4()),
                        user_id=user_id,
                        thread_key=target_key,
                        plan_version_id=version.id,
                        client_turn_id=msg.client_turn_id,
                        role=msg.role,
                        content=msg.content,
                        meta=dict(msg.meta) if isinstance(msg.meta, dict) else {},
                        seq=idx,
                        created_at=msg.created_at,
                    )
                )

    async def list_chat_messages(
        self, token_hash: bytes, plan_version_id: str | None
    ) -> PlanChatHistoryResponse:
        async with self._account(token_hash) as (database, user, _now):
            if plan_version_id is not None:
                await self._owned_version(database, user.id, plan_version_id)
            thread_key = self._chat_thread_key(plan_version_id)
            rows = (
                await database.scalars(
                    select(PlanChatMessageRow)
                    .where(
                        PlanChatMessageRow.user_id == user.id,
                        PlanChatMessageRow.thread_key == thread_key,
                    )
                    .order_by(PlanChatMessageRow.seq.asc(), PlanChatMessageRow.created_at.asc())
                    .limit(200)
                )
            ).all()
            items = [self._chat_message_dto(row) for row in rows]
            return PlanChatHistoryResponse(
                plan_version_id=plan_version_id,
                items=items,
                total=len(items),
            )

    async def save_chat_message(
        self, auth: PlanWrite, payload: PlanChatMessageCreateRequest
    ) -> PlanChatMessage:
        async with self._account(auth.token_hash, auth) as (database, user, now):
            plan_version_id = (
                None if payload.plan_version_id is MISSING else payload.plan_version_id
            )
            if plan_version_id is not None:
                await self._owned_version(database, user.id, plan_version_id)
            thread_key = self._chat_thread_key(plan_version_id)
            meta = payload.model_dump(
                mode="json",
                by_alias=True,
                exclude={"plan_version_id", "client_turn_id", "role", "content"},
            )
            existing = await database.scalar(
                select(PlanChatMessageRow).where(
                    PlanChatMessageRow.user_id == user.id,
                    PlanChatMessageRow.thread_key == thread_key,
                    PlanChatMessageRow.client_turn_id == payload.client_turn_id,
                )
            )
            if existing is not None:
                existing.role = payload.role
                existing.content = payload.content
                existing.meta = meta
                row = existing
            else:
                max_seq = await database.scalar(
                    select(func.max(PlanChatMessageRow.seq)).where(
                        PlanChatMessageRow.user_id == user.id,
                        PlanChatMessageRow.thread_key == thread_key,
                    )
                )
                row = PlanChatMessageRow(
                    id=str(uuid4()),
                    user_id=user.id,
                    thread_key=thread_key,
                    plan_version_id=plan_version_id,
                    client_turn_id=payload.client_turn_id,
                    role=payload.role,
                    content=payload.content,
                    meta=meta,
                    seq=(max_seq or 0) + 1,
                    created_at=timestamp(now),
                )
                database.add(row)
                await database.flush()
            return self._chat_message_dto(row)

    async def clear_chat_messages(self, auth: PlanWrite, plan_version_id: str | None) -> None:
        async with self._account(auth.token_hash, auth) as (database, user, _now):
            if plan_version_id is not None:
                await self._owned_version(database, user.id, plan_version_id)
            thread_key = self._chat_thread_key(plan_version_id)
            await database.execute(
                delete(PlanChatMessageRow).where(
                    PlanChatMessageRow.user_id == user.id,
                    PlanChatMessageRow.thread_key == thread_key,
                )
            )
