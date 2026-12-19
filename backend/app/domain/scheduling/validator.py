from collections import Counter, defaultdict
from datetime import UTC, date

from app.domain.contract_types import ViolationCode

from .constraints import MINUTE, ScheduleConstraints, covered, overlaps
from .rhythm import REST
from .schemas import Placement, ScheduleInput, ValidationResult, Violation


def validate_schedule(data: ScheduleInput, placements: list[Placement]) -> ValidationResult:
    """Validate placements against the original input, independently of scheduling order."""
    limits = ScheduleConstraints(data)
    tasks = {task.task_key: task for task in data.tasks}
    completed = {task.task_key: task.completed_at.astimezone(UTC) for task in data.completed_tasks}
    keys = Counter(item.task_key for item in placements)
    intervals = {
        item.task_key: (item.start_at.astimezone(UTC), item.end_at.astimezone(UTC))
        for item in placements
        if keys[item.task_key] == 1
    }
    usage: Counter[date] = Counter()
    users_by_day: dict[date, set[str]] = defaultdict(set)
    violations: list[Violation] = []

    def record(code: ViolationCode, *task_keys: str, day: date | None = None) -> None:
        violations.append(
            Violation(code=code, task_keys=sorted(set(task_keys)), date=day, details={})
        )

    for key, count in sorted(keys.items()):
        if key not in tasks:
            record("UNKNOWN_TASK", key)
        if count > 1:
            record("DUPLICATE_TASK", key)
    for key, task in sorted(tasks.items()):
        if task.required and key not in keys:
            record("MISSING_REQUIRED_TASK", key)
        if key not in intervals:
            continue
        start, end = intervals[key]
        if end - start != MINUTE * task.estimated_minutes:
            record("INVALID_DURATION", key)
        if start < limits.lower:
            record("BEFORE_START", key)
        if not covered(start, end, limits.availability):
            record("OUTSIDE_AVAILABILITY", key)
        if overlaps(start, end, limits.busy):
            record("BUSY_OVERLAP", key)
        if end > limits.exams[task.course_id]:
            record("EXAM_DEADLINE", key)
        if task.fixed_start_at is not None and start != task.fixed_start_at.astimezone(UTC):
            record("FIXED_SLOT_CONFLICT", key)
        if task.blocked_reason is not None:
            record("BLOCKED_TASK", key)
        for predecessor in sorted(task.dependency_task_keys):
            finish = (
                intervals[predecessor][1]
                if predecessor in intervals
                else completed.get(predecessor)
            )
            if finish is None or finish > start:
                record("DEPENDENCY_UNMET", key, predecessor)
        for day, minutes in limits.load(start, end).items():
            usage[day] += minutes
            users_by_day[day].add(key)

    ordered = sorted((start, end, key) for key, (start, end) in intervals.items() if key in tasks)
    if data.focus_minutes:
        previous = None
        streak = []
        minutes = 0
        for start, end, key in ordered:
            if previous is None or start - previous >= REST:
                streak = []
                minutes = 0
            streak.append(key)
            minutes += (end - start) // MINUTE
            if len(streak) > 1 and minutes > data.focus_minutes:
                record("FIXED_SLOT_CONFLICT", *streak)
            previous = end
    for index, (_, end, key) in enumerate(ordered):
        for next_start, _, next_key in ordered[index + 1 :]:
            if next_start >= end:
                break
            record("TASK_OVERLAP", key, next_key)
    for day, minutes in sorted(usage.items()):
        if minutes > limits.capacity.get(day, 0):
            record("DAILY_LIMIT_EXCEEDED", *users_by_day[day], day=day)
    return ValidationResult(valid=not violations, violations=violations)
