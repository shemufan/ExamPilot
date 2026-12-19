from datetime import UTC
from datetime import date as CalendarDate
from graphlib import CycleError, TopologicalSorter
from typing import Annotated, Literal, Self

from pydantic import Field, model_validator

from app.domain.contract_types import (
    Feasibility,
    Identifier,
    JsonDetails,
    Minutes,
    MinuteTimestamp,
    Priority,
    ReasonText,
    Score,
    ShortText,
    TaskKind,
    Timestamp,
    Timezone,
    UnscheduledReason,
    ViolationCode,
)
from app.domain.dto import StrictDTO, UniqueIds


class TimeWindow(StrictDTO):
    start_at: MinuteTimestamp
    end_at: MinuteTimestamp

    @model_validator(mode="after")
    def ordered_window(self) -> Self:
        if self.start_at.astimezone(UTC) >= self.end_at.astimezone(UTC):
            raise ValueError("A time window must have start_at < end_at")
        return self


class DayLimit(StrictDTO):
    date: CalendarDate
    max_minutes: Annotated[int, Field(ge=0, le=1440)]


class CompletedTask(StrictDTO):
    task_key: Identifier
    completed_at: Timestamp


class Dependency(StrictDTO):
    predecessor_key: Identifier
    successor_key: Identifier

    @model_validator(mode="after")
    def distinct_tasks(self) -> Self:
        if self.predecessor_key == self.successor_key:
            raise ValueError("A task cannot depend on itself")
        return self


class ScheduleCourse(StrictDTO):
    course_id: Identifier
    exam_at: MinuteTimestamp
    priority: Priority


class BusyWindow(TimeWindow):
    counts_toward_daily_limit: bool


class UsedDay(StrictDTO):
    date: CalendarDate
    used_minutes: Annotated[int, Field(ge=0)]


class ScheduleTask(StrictDTO):
    task_key: Identifier
    course_id: Identifier
    knowledge_point_ids: Annotated[UniqueIds, Field(min_length=1, max_length=20)]
    title: ShortText
    kind: TaskKind
    reason: ReasonText
    required: bool
    estimated_minutes: Minutes
    priority: Priority
    mastery_score: Score | None
    dependency_task_keys: UniqueIds
    fixed_start_at: MinuteTimestamp | None
    blocked_reason: Literal["SOURCE_UNAVAILABLE", "COURSE_UNAVAILABLE"] | None

    @model_validator(mode="after")
    def optional_diagnostic_is_optional(self) -> Self:
        if self.kind == "optional_diagnostic" and self.required:
            raise ValueError("Optional diagnostic cannot be required")
        if self.task_key in self.dependency_task_keys:
            raise ValueError("A task cannot depend on itself")
        return self


class ScheduleInput(StrictDTO):
    schema_version: Literal["1.0"]
    timezone: Timezone
    now_at: Timestamp
    planning_start_at: MinuteTimestamp
    courses: Annotated[list[ScheduleCourse], Field(min_length=1, max_length=10)]
    availability: list[TimeWindow]
    daily_limits: list[DayLimit]
    tasks: Annotated[list[ScheduleTask], Field(max_length=200)]
    completed_tasks: list[CompletedTask]
    fixed_busy_windows: list[BusyWindow]
    fixed_daily_used: list[UsedDay]
    # Old drafts lack a policy and retain the historical placement rules.
    focus_minutes: Annotated[int, Field(ge=0, le=120)] = 0
    sprint_days: Annotated[int, Field(ge=0, le=30)] = 0
    balanced: bool = False
    spaced: bool = False
    review_dates: dict[str, CalendarDate] = Field(default_factory=dict)

    @model_validator(mode="after")
    def structural_references(self) -> Self:
        course_ids = [course.course_id for course in self.courses]
        task_keys = [task.task_key for task in self.tasks]
        completed_keys = [task.task_key for task in self.completed_tasks]
        for values in (
            course_ids,
            task_keys,
            completed_keys,
            [item.date for item in self.daily_limits],
            [item.date for item in self.fixed_daily_used],
        ):
            if len(values) != len(set(values)):
                raise ValueError("Duplicate contract identities")
        if set(task_keys) & set(completed_keys):
            raise ValueError("Completed tasks cannot also be pending")
        known_keys = set(task_keys) | set(completed_keys)
        tasks_by_key = {task.task_key: task for task in self.tasks}
        for task in self.tasks:
            if task.course_id not in course_ids:
                raise ValueError("Task refers to an unknown course")
            if not set(task.dependency_task_keys) <= known_keys:
                raise ValueError("Task refers to an unknown dependency")
        try:
            order = tuple(
                TopologicalSorter(
                    {task.task_key: task.dependency_task_keys for task in self.tasks}
                ).static_order()
            )
        except CycleError:
            raise ValueError("DEPENDENCY_CYCLE") from None
        diagnostic_path: set[str] = set()
        for key in order:
            task = tasks_by_key.get(key)
            if task is None:
                continue
            has_optional_diagnostic = bool(diagnostic_path.intersection(task.dependency_task_keys))
            if task.required and has_optional_diagnostic:
                raise ValueError("Required work cannot depend on an optional diagnostic")
            if task.kind == "optional_diagnostic" or has_optional_diagnostic:
                diagnostic_path.add(key)
        return self


class Placement(TimeWindow):
    task_key: Identifier


class UnscheduledTask(StrictDTO):
    task_key: Identifier
    reason_code: UnscheduledReason
    reason: ReasonText
    blocking_task_keys: UniqueIds


class Violation(StrictDTO):
    code: ViolationCode
    task_keys: UniqueIds
    date: CalendarDate | None
    details: JsonDetails


class ScheduleResult(StrictDTO):
    schema_version: Literal["1.0"]
    scheduled_tasks: list[Placement]
    unscheduled_tasks: list[UnscheduledTask]
    violations: list[Violation]
    feasibility: Feasibility
    gap_minutes: Annotated[int, Field(ge=1)] | None

    @model_validator(mode="after")
    def consistent_result(self) -> Self:
        if (self.feasibility == "proven_insufficient") != (self.gap_minutes is not None):
            raise ValueError("Only proven_insufficient has a positive gap_minutes")
        if self.feasibility == "feasible" and self.violations:
            raise ValueError("A feasible schedule cannot contain violations")
        keys = [placement.task_key for placement in self.scheduled_tasks]
        rejected_keys = [task.task_key for task in self.unscheduled_tasks]
        if len(set(keys)) != len(keys) or len(set(rejected_keys)) != len(rejected_keys):
            raise ValueError("Duplicate task result")
        if set(keys) & set(rejected_keys):
            raise ValueError("A task cannot be both scheduled and unscheduled")
        return self


class ValidationResult(StrictDTO):
    valid: bool
    violations: list[Violation]

    @model_validator(mode="after")
    def consistent_validation(self) -> Self:
        if self.valid != (not self.violations):
            raise ValueError("valid must agree with violations")
        return self
