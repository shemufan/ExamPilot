from typing import Annotated, Literal, Self

from pydantic import Field, model_validator

from app.domain.contract_types import (
    DescriptionText,
    Identifier,
    KnowledgeOrigin,
    MinuteTimestamp,
    PlanningBasis,
    Priority,
    Score,
    ShortText,
    TaskKind,
)
from app.domain.dto import StrictDTO, UniqueIds
from app.domain.scheduling.schemas import CompletedTask, DayLimit, Dependency, TimeWindow

__all__ = [
    "CompletedTask",
    "DayLimit",
    "Dependency",
    "TimeWindow",
    "EvidenceChunk",
    "SourceRef",
    "KnowledgeRef",
    "MasterySnapshot",
    "CourseSnapshot",
    "RemainingTask",
]


class EvidenceChunk(StrictDTO):
    chunk_id: Identifier
    material_id: Identifier
    page: Annotated[int, Field(ge=1)]
    text: Annotated[str, Field(min_length=1, json_schema_extra={"x-max-tokenizer-tokens": 384})]


class SourceRef(StrictDTO):
    chunk_id: Identifier
    material_id: Identifier
    file_name: Annotated[str, Field(min_length=1)]
    page: Annotated[int, Field(ge=1)]
    valid: bool


class KnowledgeRef(StrictDTO):
    knowledge_point_id: Identifier
    course_id: Identifier
    title: ShortText
    chapter: ShortText
    description: DescriptionText
    source_chunk_ids: UniqueIds
    origin: KnowledgeOrigin
    included: bool


class MasterySnapshot(StrictDTO):
    knowledge_point_id: Identifier
    basis: PlanningBasis
    score: Score | None
    sample_count: Annotated[int, Field(ge=0)]

    @model_validator(mode="after")
    def unknown_has_no_score(self) -> Self:
        if (self.basis == "unknown") != (self.score is None):
            raise ValueError("unknown requires a null score; evidence requires a score")
        return self


class CourseSnapshot(StrictDTO):
    course_id: Identifier
    exam_at: MinuteTimestamp
    priority: Priority
    knowledge_points: list[KnowledgeRef]

    @model_validator(mode="after")
    def course_scope(self) -> Self:
        keys = [point.knowledge_point_id for point in self.knowledge_points]
        if len(keys) != len(set(keys)):
            raise ValueError("Duplicate knowledge point")
        if any(
            point.course_id != self.course_id or not point.included
            for point in self.knowledge_points
        ):
            raise ValueError("Only the selected course scope is allowed")
        return self


class RemainingTask(StrictDTO):
    task_key: Identifier
    course_id: Identifier
    knowledge_point_ids: Annotated[UniqueIds, Field(min_length=1, max_length=20)]
    title: ShortText
    kind: TaskKind
    required: bool
    remaining_minutes: Annotated[int, Field(ge=1, le=1440)]
    priority: Priority
    reason: Annotated[str, Field(min_length=1, max_length=2000)]
    dependency_task_keys: UniqueIds
    status: Literal["not_started", "in_progress"]

    @model_validator(mode="after")
    def pending_status(self) -> Self:
        if self.status not in {"not_started", "in_progress"}:
            raise ValueError("Completed work is passed separately")
        if self.kind == "optional_diagnostic" and self.required:
            raise ValueError("Optional diagnostic cannot be required")
        return self
