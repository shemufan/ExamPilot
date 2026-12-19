"""Soft day targets and continuous-study limits, in the student's calendar."""

from collections import Counter
from datetime import date, datetime

from .constraints import DAY, MINUTE, Interval, ScheduleConstraints, day_end
from .schemas import ScheduleInput, ScheduleTask

REST = 10 * MINUTE


def interval_days(score: float, samples: int) -> int:
    # A single correct answer is weak evidence for a long interval.
    days = 1 if score < 60 else 2 if score < 80 else 4 if score < 90 else 7
    return min(days, 3) if samples == 1 else days


def clusters(windows: list[Interval]) -> list[tuple[datetime, datetime, int]]:
    result = []
    for start, end in sorted(windows):
        minutes = (end - start) // MINUTE
        if result and start - result[-1][1] < REST:
            start, _, prior = result.pop()
            minutes += prior
        result.append((start, end, minutes))
    return result


def rested(
    free: list[Interval], occupied: list[Interval], duration: int, limit: int
) -> list[Interval]:
    if not limit or not occupied:
        return free
    groups = clusters(occupied)
    result = []
    i = 0
    for left, right in free:
        while i < len(groups) and groups[i][1] <= left:
            i += 1
        if i < len(groups) and groups[i][0] < left:
            # Short gap inside an existing cluster.
            if groups[i][2] + duration <= limit:
                result.append((left, right))
            continue
        before = groups[i - 1] if i else None
        after = groups[i] if i < len(groups) else None
        if before and before[2] + duration > limit:
            left = max(left, before[1] + REST)
        if after and after[2] + duration > limit:
            right = min(right, after[0] - REST)
        if before and after and before[2] + duration + after[2] > limit:
            # Avoid bridging two individually legal focus periods.
            if left + duration * MINUTE <= after[0] - REST:
                right = min(right, after[0] - REST)
            else:
                left = max(left, before[1] + REST)
        if left < right:
            result.append((left, right))
    return result


class Rhythm:
    def __init__(self, data: ScheduleInput, limits: ScheduleConstraints):
        self.limits = limits
        self.data = data
        self.days: dict[str, list[date]] = {}
        self.load: Counter[tuple[str, date]] = Counter()
        self.total = Counter(t.course_id for t in data.tasks if t.required)
        self.count: Counter[str] = Counter()
        self.recent: dict[str, date] = {}
        self.capacity: Counter[date] = Counter()
        for start, end in limits.free:
            if end > limits.lower:
                self.capacity.update(limits.load(max(start, limits.lower), end))
        for day in self.capacity:
            self.capacity[day] = min(self.capacity[day], limits.capacity.get(day, 0))
        for cid, exam in limits.exams.items():
            self.days[cid] = sorted(
                day
                for day, amount in self.capacity.items()
                if amount and day <= self.local(exam - MINUTE)
            )

    def local(self, t: datetime) -> date:
        return t.astimezone(self.limits.zone).date()

    def add(self, task: ScheduleTask, window: Interval):
        day = self.local(window[0])
        self.load[task.course_id, day] += task.estimated_minutes
        self.count[task.course_id] += 1
        for point in task.knowledge_point_ids:
            self.recent[point] = day

    def target(self, task: ScheduleTask) -> date:
        cid = task.course_id
        days = self.days[cid]
        fallback = self.local(self.limits.lower)
        if not days:
            return fallback
        due = []
        if self.data.spaced:
            for point in task.knowledge_point_ids:
                if point in self.recent:
                    due.append(
                        self.recent[point]
                        + DAY
                        * interval_days(
                            task.mastery_score if task.mastery_score is not None else 65, 2
                        )
                    )
                elif point in self.data.review_dates:
                    due.append(self.data.review_dates[point])
        if due:
            return max(fallback, min(min(due), days[-1]))
        # Spread a course over its own horizon, with more slots near the exam.
        fraction = min(1, self.count[cid] / max(1, self.total[cid] - 1))
        exam = self.local(self.limits.exams[cid])
        weights = [
            self.capacity[d]
            * (
                1.6
                if self.data.sprint_days and 0 <= (exam - d).days <= self.data.sprint_days
                else 1
            )
            for d in days
        ]
        remaining = sum(weights) * fraction
        for day, weight in zip(days, weights, strict=True):
            if remaining < weight:
                return day
            remaining -= weight
        return days[-1]

    def rank(self, task: ScheduleTask, window: Interval, target: date, usage: Counter[date]):
        day = self.local(window[0])
        capacity = max(1, self.capacity[day])
        distance = abs((day - target).days)
        if self.data.spaced and any(
            k in self.data.review_dates or k in self.recent for k in task.knowledge_point_ids
        ):
            # For a recall, choose the nearest feasible date before load balancing.
            return distance + (usage[day] / capacity) * 0.25, window[0]
        # Normalized daily load, repeat-course penalty and deviation from review day.
        load = (usage[day] + task.estimated_minutes / 2) / capacity
        repeat = self.load[task.course_id, day] / capacity
        return load + repeat * 0.65 + distance * 0.095, window[0]

    def daily_windows(self, free: list[Interval], earliest: datetime, latest: datetime):
        for start, end in free:
            start, end = max(start, earliest), min(end, latest)
            while start < end:
                boundary = day_end(self.local(start), self.limits.zone)
                yield start, min(boundary, end)
                start = boundary
