from collections import Counter
from collections.abc import Iterable, Iterator
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from .schemas import ScheduleInput

type Interval = tuple[datetime, datetime]
MINUTE = timedelta(minutes=1)
DAY = timedelta(days=1)


def ceil_minute(value: datetime) -> datetime:
    value = value.astimezone(UTC)
    elapsed = value.second or value.microsecond
    return value.replace(second=0, microsecond=0) + (MINUTE if elapsed else timedelta())


def union(intervals: Iterable[Interval]) -> list[Interval]:
    result: list[Interval] = []
    for start, end in sorted(intervals):
        if result and start <= result[-1][1]:
            result[-1] = (result[-1][0], max(end, result[-1][1]))
        else:
            result.append((start, end))
    return result


def subtract(intervals: Iterable[Interval], blocked: list[Interval]) -> Iterator[Interval]:
    for start, end in intervals:
        for left, right in blocked:
            if right <= start:
                continue
            if left >= end:
                break
            if start < left:
                yield start, left
            start = max(start, right)
            if start >= end:
                break
        if start < end:
            yield start, end


def covered(start: datetime, end: datetime, windows: list[Interval]) -> bool:
    return any(left <= start and end <= right for left, right in windows)


def overlaps(start: datetime, end: datetime, windows: list[Interval]) -> bool:
    return any(left < end and start < right for left, right in windows)


def day_end(day: date, zone: ZoneInfo) -> datetime:
    return datetime.combine(day + DAY, time.min, zone).astimezone(UTC)


def day_minutes(start: datetime, end: datetime, zone: ZoneInfo) -> Iterator[tuple[date, int]]:
    while start < end:
        local_date = start.astimezone(zone).date()
        stop = min(end, day_end(local_date, zone))
        yield local_date, (stop - start) // MINUTE
        start = stop


class ScheduleConstraints:
    def __init__(self, data: ScheduleInput) -> None:
        self.zone = ZoneInfo(data.timezone)
        self.lower = max(ceil_minute(data.now_at), data.planning_start_at.astimezone(UTC))
        self.courses = {course.course_id: course for course in data.courses}
        self.exams = {key: course.exam_at.astimezone(UTC) for key, course in self.courses.items()}
        self.availability = union(
            (window.start_at.astimezone(UTC), window.end_at.astimezone(UTC))
            for window in data.availability
        )
        self.busy = union(
            (window.start_at.astimezone(UTC), window.end_at.astimezone(UTC))
            for window in data.fixed_busy_windows
        )
        occupied = union(
            (window.start_at.astimezone(UTC), window.end_at.astimezone(UTC))
            for window in data.fixed_busy_windows
            if window.counts_toward_daily_limit
        )
        usage = Counter({day.date: day.used_minutes for day in data.fixed_daily_used})
        for start, end in occupied:
            for day, minutes in day_minutes(start, end, self.zone):
                usage[day] += minutes
        self.capacity = {
            limit.date: max(0, limit.max_minutes - usage[limit.date]) for limit in data.daily_limits
        }
        self.free = list(subtract(self.availability, self.busy))

    def load(self, start: datetime, end: datetime) -> dict[date, int]:
        return dict(day_minutes(start, end, self.zone))

    def capacity_before(self, deadline: datetime) -> int:
        minutes: Counter[date] = Counter()
        for start, end in self.free:
            for day, amount in day_minutes(max(start, self.lower), min(end, deadline), self.zone):
                minutes[day] += amount
        return sum(min(amount, self.capacity.get(day, 0)) for day, amount in minutes.items())
