from collections import Counter
from datetime import UTC, date, datetime
from graphlib import TopologicalSorter

from app.domain.contract_types import UnscheduledReason

from .constraints import (
    MINUTE,
    Interval,
    ScheduleConstraints,
    ceil_minute,
    covered,
    day_end,
    overlaps,
    subtract,
    union,
)
from .rhythm import Rhythm, rested
from .schemas import (
    Placement,
    ScheduleInput,
    ScheduleResult,
    ScheduleTask,
    UnscheduledTask,
    Violation,
)
from .validator import validate_schedule

_REASONS = {
    "SOURCE_UNAVAILABLE": "任务的资料来源不可用。",
    "COURSE_UNAVAILABLE": "任务所属课程不可用。",
    "DEPENDENCY_UNSCHEDULED": "前置任务尚未完成或排入。",
    "FIXED_SLOT_CONFLICT": "固定时段与当前约束冲突。",
    "NO_CONTIGUOUS_SLOT": "没有足够长的连续可用时段。",
    "NO_TIME_BEFORE_EXAM": "截止前的时间不足以安排任务。",
    "DAILY_LIMIT_REACHED": "连续时段的每日学习额度不足。",
}


def _rejection(
    key: str, code: UnscheduledReason, blockers: list[str] | None = None
) -> UnscheduledTask:
    return UnscheduledTask(
        task_key=key, reason_code=code, reason=_REASONS[code], blocking_task_keys=blockers or []
    )


def _reserve_fixed(
    tasks: list[ScheduleTask], limits: ScheduleConstraints, rejected: dict[str, UnscheduledTask]
) -> tuple[dict[str, Interval], Counter[date]]:
    candidates: dict[str, Interval] = {}
    for task in tasks:
        if task.fixed_start_at is None or task.task_key in rejected:
            continue
        start = task.fixed_start_at.astimezone(UTC)
        end = start + MINUTE * task.estimated_minutes
        if (
            start < limits.lower
            or end > limits.exams[task.course_id]
            or not covered(start, end, limits.availability)
            or overlaps(start, end, limits.busy)
            or any(
                amount > limits.capacity.get(day, 0)
                for day, amount in limits.load(start, end).items()
            )
        ):
            rejected[task.task_key] = _rejection(task.task_key, "FIXED_SLOT_CONFLICT")
        else:
            candidates[task.task_key] = (start, end)

    for key, (start, end) in candidates.items():
        others = sorted(
            other
            for other, (left, right) in candidates.items()
            if other != key and left < end and start < right
        )
        if others:
            rejected[key] = _rejection(key, "FIXED_SLOT_CONFLICT", others)
    load = {
        key: limits.load(start, end)
        for key, (start, end) in candidates.items()
        if key not in rejected
    }
    total: Counter[date] = Counter()
    for days in load.values():
        total.update(days)
    for key, days in load.items():
        if any(total[day] > limits.capacity.get(day, 0) for day in days):
            rejected[key] = _rejection(key, "FIXED_SLOT_CONFLICT")
    reserved = {key: window for key, window in candidates.items() if key not in rejected}
    usage: Counter[date] = Counter()
    for key in reserved:
        usage.update(load[key])
    return reserved, usage


def _find_slot(
    task: ScheduleTask,
    earliest: datetime,
    latest: datetime,
    free: list[Interval],
    limits: ScheduleConstraints,
    usage: Counter[date],
) -> tuple[Interval | None, UnscheduledReason]:
    duration = MINUTE * task.estimated_minutes
    if earliest + duration > latest:
        return None, "NO_TIME_BEFORE_EXAM"
    contiguous = False
    for left, right in free:
        start, end_limit = max(left, earliest), min(right, latest)
        while start + duration <= end_limit:
            end = start + duration
            contiguous = True
            load = limits.load(start, end)
            excess = [
                day
                for day, minutes in load.items()
                if minutes + usage[day] > limits.capacity.get(day, 0)
            ]
            if not excess:
                return (start, end), "NO_CONTIGUOUS_SLOT"
            first_day = start.astimezone(limits.zone).date()
            boundary = day_end(first_day, limits.zone)
            # Moving within the first day can only reduce that day's share. If a later
            # day is over budget, it stays over budget until the start leaves this day.
            if first_day in excess:
                remaining = max(0, limits.capacity.get(first_day, 0) - usage[first_day])
                boundary -= remaining * MINUTE
            start = max(start + MINUTE, ceil_minute(boundary))
    return None, "DAILY_LIMIT_REACHED" if contiguous else "NO_CONTIGUOUS_SLOT"


def schedule_tasks(data: ScheduleInput) -> ScheduleResult:
    result = _schedule(data, data.balanced)
    if data.balanced and result.feasibility != "feasible":
        # A soft target must not consume the last feasible slot of a dependent task.
        compact = _schedule(data, False)
        if compact.feasibility == "feasible" or len(compact.scheduled_tasks) > len(
            result.scheduled_tasks
        ):
            return compact
    return result


def _schedule(data: ScheduleInput, balance: bool) -> ScheduleResult:
    limits = ScheduleConstraints(data)
    tasks = {task.task_key: task for task in data.tasks}
    dependencies = {
        key: set(task.dependency_task_keys) & tasks.keys() for key, task in tasks.items()
    }
    completed = {task.task_key: task.completed_at.astimezone(UTC) for task in data.completed_tasks}
    rejected = {
        key: _rejection(key, task.blocked_reason)
        for key, task in tasks.items()
        if task.blocked_reason is not None
    }
    reserved, usage = _reserve_fixed(data.tasks, limits, rejected)
    fixed_bounds: dict[str, datetime] = {}
    order = tuple(TopologicalSorter(dependencies).static_order())
    for key in reversed(order):
        bounds = [
            bound
            for bound in (fixed_bounds.get(key), reserved[key][0] if key in reserved else None)
            if bound is not None
        ]
        if bounds:
            bound = min(bounds)
            for predecessor in dependencies[key]:
                fixed_bounds[predecessor] = min(bound, fixed_bounds.get(predecessor, bound))

    rhythm = Rhythm(data, limits) if balance else None
    last_course = None
    for fixed_key, window in reserved.items():
        if rhythm:
            rhythm.add(tasks[fixed_key], window)

    def priority(key: str) -> tuple:
        task = tasks[key]
        return (
            not task.required,
            task.course_id == last_course if balance else False,
            limits.exams[task.course_id],
            -limits.courses[task.course_id].priority,
            task.mastery_score is None,
            task.mastery_score if task.mastery_score is not None else 100,
            -task.priority,
            key,
        )

    occupied = union(reserved.values())
    placed: dict[str, Interval] = {}
    pending = set(tasks)
    while pending:
        key = min((key for key in pending if not dependencies[key] & pending), key=priority)
        pending.remove(key)
        if key in rejected:
            continue
        task = tasks[key]
        blockers = sorted(dependencies[key] & rejected.keys())
        if blockers:
            rejected[key] = _rejection(key, "DEPENDENCY_UNSCHEDULED", blockers)
            continue
        finished = [
            placed[item][1] if item in placed else completed[item]
            for item in task.dependency_task_keys
        ]
        earliest = max(limits.lower, *finished) if finished else limits.lower
        earliest = ceil_minute(earliest)
        if (
            data.spaced
            and not task.required
            and task.kind == "review"
            and finished
            and key not in reserved
        ):
            earliest = max(
                earliest, day_end(max(finished).astimezone(limits.zone).date(), limits.zone)
            )
        exam = limits.exams[task.course_id]
        latest = min(exam, fixed_bounds.get(key, exam))
        if key in reserved:
            start, end = reserved[key]
            if start < earliest or end > latest:
                rejected[key] = _rejection(
                    key, "FIXED_SLOT_CONFLICT", sorted(task.dependency_task_keys)
                )
            else:
                placed[key] = (start, end)
            continue
        free = list(subtract(limits.free, occupied))
        free = rested(
            [(max(a, earliest), min(b, latest)) for a, b in free if a < latest and b > earliest],
            occupied,
            task.estimated_minutes,
            data.focus_minutes,
        )
        interval, failure = _find_slot(task, earliest, latest, free, limits, usage)
        if interval and rhythm:
            target = rhythm.target(task)
            options = [interval]
            for start, stop in rhythm.daily_windows(free, earliest, latest):
                end = start + MINUTE * task.estimated_minutes
                day = rhythm.local(start)
                if end <= stop and usage[day] + task.estimated_minutes <= limits.capacity.get(
                    day, 0
                ):
                    options.append((start, end))
            interval = min(options, key=lambda w: rhythm.rank(task, w, target, usage))
            rhythm.add(task, interval)
            last_course = task.course_id
        if interval is None:
            rejected[key] = _rejection(key, failure)
            if failure == "NO_CONTIGUOUS_SLOT" and data.focus_minutes:
                rejected[key].reason = "连续时段不足，请核对任务时长和学习周期之间的 10 分钟休息。"
        else:
            placed[key] = interval
            occupied = union([*occupied, interval])
            usage.update(limits.load(*interval))

    placements = [
        Placement(task_key=key, start_at=start, end_at=end)
        for key, (start, end) in sorted(placed.items(), key=lambda item: (item[1][0], item[0]))
    ]
    validation = validate_schedule(data, placements)
    gap = 0
    violations = list(validation.violations)
    if not validation.valid:
        violations.extend(
            Violation(
                code="FIXED_SLOT_CONFLICT",
                task_keys=[key],
                date=None,
                details={"blockingTaskKeys": item.blocking_task_keys},
            )
            for key, item in sorted(rejected.items())
            if item.reason_code == "FIXED_SLOT_CONFLICT"
        )
        demand: Counter[datetime] = Counter()
        for task in data.tasks:
            if task.required:
                demand[limits.exams[task.course_id]] += task.estimated_minutes
        cumulative = 0
        for exam, minutes in sorted(demand.items()):
            cumulative += minutes
            gap = max(gap, cumulative - limits.capacity_before(exam))
    return ScheduleResult(
        schema_version="1.0",
        scheduled_tasks=placements,
        unscheduled_tasks=[rejected[key] for key in sorted(rejected)],
        violations=violations,
        feasibility="feasible"
        if validation.valid
        else "proven_insufficient"
        if gap
        else "not_found",
        gap_minutes=gap or None,
    )
