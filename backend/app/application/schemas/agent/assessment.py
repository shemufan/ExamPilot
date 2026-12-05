from typing import Annotated, Literal, Self

from pydantic import Field, model_validator

from app.domain.contract_types import (
    AssessmentKind,
    Identifier,
    OptionId,
    OptionText,
    QuestionText,
    ReasonText,
)
from app.domain.dto import StrictDTO, UniqueIds

from .common import EvidenceChunk, KnowledgeRef


class QuestionAllocation(StrictDTO):
    knowledge_point_id: Identifier
    count: Annotated[int, Field(ge=1)]


class AssessmentInput(StrictDTO):
    schema_version: Literal["1.0"]
    course_id: Identifier
    kind: AssessmentKind
    question_count: Annotated[int, Field(ge=1, le=10)]
    knowledge_points: Annotated[list[KnowledgeRef], Field(min_length=1, max_length=20)]
    evidence_chunks: Annotated[list[EvidenceChunk], Field(min_length=1, max_length=40)]
    question_allocations: Annotated[list[QuestionAllocation], Field(min_length=1, max_length=20)]

    @model_validator(mode="after")
    def allocated_batch(self) -> Self:
        point_ids = [point.knowledge_point_id for point in self.knowledge_points]
        allocation_ids = [item.knowledge_point_id for item in self.question_allocations]
        chunk_ids = [chunk.chunk_id for chunk in self.evidence_chunks]
        for values in (point_ids, allocation_ids, chunk_ids):
            if len(values) != len(set(values)):
                raise ValueError("Duplicate identity in assessment input")
        if set(point_ids) != set(allocation_ids):
            raise ValueError("Allocations must describe exactly the selected knowledge points")
        if sum(item.count for item in self.question_allocations) != self.question_count:
            raise ValueError("Allocations must sum to question_count")
        if any(
            point.course_id != self.course_id or not point.included or not point.source_chunk_ids
            for point in self.knowledge_points
        ):
            raise ValueError("Assessment requires selected, sourced points in the same course")
        return self


class QuestionOption(StrictDTO):
    option_id: OptionId
    text: OptionText


class QuestionFields(StrictDTO):
    knowledge_point_id: Identifier
    stem: QuestionText
    options: Annotated[list[QuestionOption], Field(min_length=4, max_length=4)]
    correct_option_id: OptionId
    explanation: ReasonText
    source_chunk_ids: Annotated[UniqueIds, Field(min_length=1, max_length=5)]

    @model_validator(mode="after")
    def four_distinct_options(self) -> Self:
        if {item.option_id for item in self.options} != {"A", "B", "C", "D"}:
            raise ValueError("Options must contain A/B/C/D exactly once")
        texts = [" ".join(item.text.split()).casefold() for item in self.options]
        if len(texts) != len(set(texts)):
            raise ValueError("Option texts must be distinct")
        return self


class QuestionCandidate(QuestionFields):
    local_key: Identifier


class ValidatedQuestion(QuestionFields):
    question_id: Identifier


class AssessmentOutput(StrictDTO):
    schema_version: Literal["1.0"]
    questions: Annotated[list[QuestionCandidate], Field(min_length=1, max_length=10)]

    @model_validator(mode="after")
    def distinct_questions(self) -> Self:
        keys = [question.local_key for question in self.questions]
        stems = [" ".join(question.stem.split()).casefold() for question in self.questions]
        if len(keys) != len(set(keys)) or len(stems) != len(set(stems)):
            raise ValueError("Duplicate question key or normalized stem")
        return self
