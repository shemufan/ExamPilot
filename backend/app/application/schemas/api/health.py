from typing import Literal

from pydantic import BaseModel, ConfigDict
from pydantic.alias_generators import to_camel


class ApiModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, alias_generator=to_camel)


class HealthResponse(ApiModel):
    status: Literal["ok"] = "ok"
    service: Literal["exampilot-api"] = "exampilot-api"


class DatabaseHealthResponse(ApiModel):
    status: Literal["ok"] = "ok"
    database: Literal["ok"] = "ok"
    pgvector: Literal["ok"] = "ok"


class ErrorDetail(ApiModel):
    code: str
    message: str
    details: dict[str, object]
    retryable: bool
    request_id: str


class ErrorResponse(ApiModel):
    error: ErrorDetail
