from typing import Annotated, Literal, Self

from pydantic import Field, model_validator

from app.domain.contract_types import Identifier, ReasonText, ShortText
from app.domain.dto import StrictDTO, UniqueIds

from .common import EvidenceChunk


class KnowledgeInput(StrictDTO):
    schema_version: Literal["1.0"]
    course_id: Identifier
    material_id: Identifier
    material_revision: Annotated[int, Field(ge=1)]
    batch_index: Annotated[int, Field(ge=0)]
    batch_count: Annotated[int, Field(ge=1)]
    page_chunks: Annotated[list[EvidenceChunk], Field(min_length=1, max_length=8)]

    @model_validator(mode="after")
    def batch_shape(self) -> Self:
        if self.batch_index >= self.batch_count:
            raise ValueError("batch_index must be smaller than batch_count")
        if any(chunk.material_id != self.material_id for chunk in self.page_chunks):
            raise ValueError("Evidence must belong to this material")
        keys = [chunk.chunk_id for chunk in self.page_chunks]
        if len(keys) != len(set(keys)):
            raise ValueError("Duplicate chunk")
        if [chunk.page for chunk in self.page_chunks] != sorted(
            chunk.page for chunk in self.page_chunks
        ):
            raise ValueError("Chunks must be ordered by PDF page")
        return self


class KnowledgeCandidate(StrictDTO):
    local_key: Identifier
    title: ShortText
    chapter: ShortText
    description: ReasonText
    source_chunk_ids: Annotated[UniqueIds, Field(min_length=1, max_length=8)]


class KnowledgeOutput(StrictDTO):
    schema_version: Literal["1.0"]
    knowledge_points: Annotated[list[KnowledgeCandidate], Field(max_length=60)]

    @model_validator(mode="after")
    def unique_local_keys(self) -> Self:
        keys = [point.local_key for point in self.knowledge_points]
        if len(keys) != len(set(keys)):
            raise ValueError("Duplicate knowledge local_key")
        return self
