"""Strict, I/O-free internal contract primitives."""

from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict, Field

from app.domain.contract_types import Identifier
from app.domain.validation import unique_items

type UniqueIds = Annotated[
    list[Identifier], Field(json_schema_extra={"uniqueItems": True}), AfterValidator(unique_items)
]


class StrictDTO(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)
