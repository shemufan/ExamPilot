from collections import Counter
from collections.abc import Iterable
from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo

from app.domain.scheduling.schemas import ScheduleInput, TimeWindow

type Interval = tuple[datetime, datetime]


def window_union(windows: Iterable[TimeWindow]) -> list[Interval]:
    """Canonical half-open intervals in UTC, independent of list order and overlap."""
    ordered = sorted(
        (window.start_at.astimezone(UTC), window.end_at.astimezone(UTC)) for window in windows
    )
    merged: list[Interval] = []
    for start, end in ordered:
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return merged


def _overlapping(left: list[Interval], right: list[Interval]) -> list[Interval]:
    overlaps = []
    i = j = 0
    while i < len(left) and j < len(right):
        left_start, left_end = left[i]
        right_start, right_end = right[j]
        start, end = max(left_start, right_start), min(left_end, right_end)
        if start < end:
            overlaps.append((start, end))
        if left_end <= right_end:
            i += 1
        else:
            j += 1
    return overlaps


def _minutes(intervals: list[Interval], start: datetime, end: datetime) -> int:
    return sum(
        int((min(end, right) - max(start, left)).total_seconds() // 60)
        for left, right in intervals
        if max(start, left) < min(end, right)
    )


def _capacity_gaps(data: ScheduleInput) -> tuple[int, int] | None:
    now = data.now_at.astimezone(UTC)
    lower = now.replace(second=0, microsecond=0)
    if lower < now:
        lower += timedelta(minutes=1)
    lower = max(lower, data.planning_start_at.astimezone(UTC))
    deadlines = {course.course_id: course.exam_at.astimezone(UTC) for course in data.courses}
    demand: Counter[datetime] = Counter()
    for task in data.tasks:
        if task.required:
            demand[deadlines[task.course_id]] += task.estimated_minutes

    availability = window_union(data.availability)
    blocked = _overlapping(availability, window_union(data.fixed_busy_windows))
    charged = window_union(
        window for window in data.fixed_busy_windows if window.counts_toward_daily_limit
    )
    used = {day.date: day.used_minutes for day in data.fixed_daily_used}
    timezone = ZoneInfo(data.timezone)
    days = []
    for limit in data.daily_limits:
        start = datetime.combine(limit.date, time.min, timezone).astimezone(UTC)
        end = datetime.combine(limit.date + timedelta(days=1), time.min, timezone).astimezone(UTC)
        if start.second or end.second:
            return None
        deduction = used.get(limit.date, 0) + _minutes(charged, start, end)
        days.append((start, end, limit.max_minutes, max(0, limit.max_minutes - deduction)))

    cumulative = verified_gap = claimed_input_gap = 0
    for deadline, minutes in sorted(demand.items()):
        cumulative += minutes
        unverified_capacity = verified_capacity = covered_minutes = 0
        for day_start, day_end, limit, remaining_limit in days:
            start, end = max(lower, day_start), min(deadline, day_end)
            if start >= end:
                continue
            available = _minutes(availability, start, end)
            covered_minutes += available
            verified_capacity += min(available, limit)
            unverified_capacity += min(available - _minutes(blocked, start, end), remaining_limit)
        if covered_minutes != _minutes(availability, lower, deadline):
            return None
        verified_gap = max(verified_gap, cumulative - verified_capacity)
        claimed_input_gap = max(claimed_input_gap, cumulative - unverified_capacity)
    return verified_gap, claimed_input_gap


def has_verified_capacity_gap(data: ScheduleInput, claimed_minutes: int | None) -> bool:
    """Check §8.3's bound without relying on deductions absent from PlanningInput."""
    if claimed_minutes is None or claimed_minutes <= 0:
        return False
    try:
        return _capacity_gaps(data) == (claimed_minutes, claimed_minutes)
    except (OverflowError, ValueError):
        return False
