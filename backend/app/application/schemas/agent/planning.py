from typing import Annotated, Literal, Self

from pydantic import Field, model_validator

from app.domain.contract_types import (
    Identifier,
    Minutes,
    MinuteTimestamp,
    Priority,
    QuestionText,
    ReasonText,
    ShortText,
    TaskKind,
    Timestamp,
    Timezone,
)
from app.domain.dto import StrictDTO, UniqueIds

from .common import (
    CompletedTask,
    CourseSnapshot,
    DayLimit,
    Dependency,
    MasterySnapshot,
    RemainingTask,
    TimeWindow,
)


class PlanningInput(StrictDTO):
    preferred_task_minutes: Annotated[int, Field(ge=15, le=120)] = 45
    schema_version: Literal["1.0"]
    mode: Literal["initial", "replan"]
    input_revision: Annotated[int, Field(ge=1)]
    base_plan_version_id: Identifier | None
    now_at: Timestamp
    planning_start_at: MinuteTimestamp
    timezone: Timezone
    courses: Annotated[list[CourseSnapshot], Field(min_length=1, max_length=10)]
    mastery: list[MasterySnapshot]
    availability: list[TimeWindow]
    daily_limits: list[DayLimit]
    remaining_tasks: list[RemainingTask]
    completed_tasks: list[CompletedTask]
    confirmed_dependencies: list[Dependency]
    required_knowledge_point_ids: UniqueIds
    excluded_task_keys: UniqueIds
    user_instruction: QuestionText | None = None

    @model_validator(mode="after")
    def consistent_snapshot(self) -> Self:
        if self.mode == "initial":
            if (
                self.base_plan_version_id is not None
                or self.remaining_tasks
                or self.completed_tasks
                or self.confirmed_dependencies
            ):
                raise ValueError("Initial planning has no base version or existing task history")
        elif self.base_plan_version_id is None:
            raise ValueError("Replanning requires a base version")
        if any(course.exam_at <= self.now_at for course in self.courses):
            raise ValueError("Planning requires future exams relative to the supplied now_at")
        course_ids = [course.course_id for course in self.courses]
        point_ids = [
            point.knowledge_point_id for course in self.courses for point in course.knowledge_points
        ]
        mastery_ids = [point.knowledge_point_id for point in self.mastery]
        remaining_keys = [task.task_key for task in self.remaining_tasks]
        completed_keys = [task.task_key for task in self.completed_tasks]
        for values in (
            course_ids,
            point_ids,
            mastery_ids,
            remaining_keys,
            completed_keys,
            [limit.date for limit in self.daily_limits],
        ):
            if len(values) != len(set(values)):
                raise ValueError("Duplicate identity in planning snapshot")
        if set(point_ids) != set(mastery_ids):
            raise ValueError("Every scoped knowledge point requires an explicit mastery snapshot")
        if not set(self.required_knowledge_point_ids) <= set(point_ids):
            raise ValueError("Coverage refers to an unknown knowledge point")
        if set(remaining_keys) & set(completed_keys):
            raise ValueError("Completed tasks cannot also be remaining")
        return self


class TaskCandidate(StrictDTO):
    local_key: Identifier
    existing_task_key: Identifier | None
    course_id: Identifier
    knowledge_point_ids: Annotated[UniqueIds, Field(min_length=1, max_length=20)]
    title: ShortText
    kind: TaskKind
    estimated_minutes: Minutes
    priority: Priority
    reason: ReasonText
    dependency_keys: UniqueIds
    required: bool

    @model_validator(mode="after")
    def candidate_shape(self) -> Self:
        if self.local_key in self.dependency_keys:
            raise ValueError("A task cannot depend on itself")
        if self.kind == "optional_diagnostic" and self.required:
            raise ValueError("Optional diagnostic cannot be required")
        return self


class PlanningOutput(StrictDTO):
    schema_version: Literal["1.0"]
    tasks: Annotated[
        list[TaskCandidate],
        Field(
            max_length=200,
            json_schema_extra={
                "x-context-constraint": "Empty only when all required scope work is complete"
            },
        ),
    ]
    adjustment_reason: ReasonText | None
    strategy_summary: ReasonText | None = None
    thinking_steps: Annotated[list[ShortText], Field(max_length=8)] = Field(default_factory=list)

    @model_validator(mode="after")
    def unique_task_identity(self) -> Self:
        keys = [task.local_key for task in self.tasks]
        existing = [
            task.existing_task_key for task in self.tasks if task.existing_task_key is not None
        ]
        if len(keys) != len(set(keys)) or len(existing) != len(set(existing)):
            raise ValueError("Duplicate candidate identity")
        return self
