from collections.abc import Mapping, Sequence
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from .constraints import DAY, ceil_minute
from .schemas import DayLimit, TimeWindow

type LocalSlot = tuple[str, str]


def _absolute(day: date, clock: str, zone: ZoneInfo) -> datetime | None:
    if clock == "24:00":
        day += DAY
        clock = "00:00"
    local = datetime.combine(day, time.fromisoformat(clock))
    candidates = {
        candidate
        for fold in (0, 1)
        if (candidate := local.replace(tzinfo=zone, fold=fold).astimezone(UTC))
        .astimezone(zone)
        .replace(tzinfo=None)
        == local
    }
    return min(candidates) if candidates else None


def expand_availability(
    timezone: str,
    start: datetime,
    end: datetime,
    daily_limit: int,
    weekly: Mapping[int, Sequence[LocalSlot]],
    overrides: Mapping[date, tuple[Sequence[LocalSlot], int | None]],
) -> tuple[list[TimeWindow], list[DayLimit]]:
    zone = ZoneInfo(timezone)
    lower, upper = ceil_minute(start), end.astimezone(UTC)
    day = lower.astimezone(zone).date()
    last = (upper - timedelta(seconds=1)).astimezone(zone).date()
    windows, limits = [], []
    while lower < upper and day <= last:
        slots, custom_limit = overrides.get(day, (weekly.get(day.isoweekday(), ()), None))
        limits.append(
            DayLimit(date=day, max_minutes=daily_limit if custom_limit is None else custom_limit)
        )
        for start_clock, end_clock in slots:
            left, right = _absolute(day, start_clock, zone), _absolute(day, end_clock, zone)
            if left is None or right is None:
                raise ValueError("Availability falls in a nonexistent local time")
            if max(left, lower) < min(right, upper):
                windows.append(TimeWindow(start_at=max(left, lower), end_at=min(right, upper)))
        day += DAY
    return windows, limits
