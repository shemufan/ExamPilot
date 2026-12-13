from typing import Annotated, Literal, Self

from pydantic import Field, model_validator

from app.domain.contract_types import Identifier, QuestionText, ReasonText
from app.domain.dto import StrictDTO, UniqueIds

from .common import EvidenceChunk


class QuestionInput(StrictDTO):
    schema_version: Literal["1.0"]
    course_id: Identifier
    question: QuestionText
    evidence_chunks: Annotated[list[EvidenceChunk], Field(max_length=10)]
    material_available: bool


class EvidenceAnswer(StrictDTO):
    type: Literal["course_evidence"]
    text: ReasonText
    source_chunk_ids: Annotated[UniqueIds, Field(min_length=1, max_length=5)]
    highlights: list[str] | None = Field(default_factory=list)


class GeneralAnswer(StrictDTO):
    type: Literal["general_explanation"]
    text: ReasonText
    source_chunk_ids: Annotated[UniqueIds, Field(max_length=0)]
    highlights: list[str] | None = Field(default_factory=list)


type QuestionAnswerPart = Annotated[EvidenceAnswer | GeneralAnswer, Field(discriminator="type")]


class QuestionOutput(StrictDTO):
    schema_version: Literal["1.0"]
    answer_parts: list[QuestionAnswerPart]
    limitations: list[ReasonText]

    @model_validator(mode="after")
    def empty_answer_requires_limitations(self) -> Self:
        if not self.answer_parts and not self.limitations:
            raise ValueError("An empty answer must explain the missing evidence")
        return self
