"""Base HTTP request/response DTO policies (camelCase JSON, strict request validation)."""

from pydantic import BaseModel, ConfigDict, TypeAdapter


class ApiRequest(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        strict=True,
        validate_by_alias=True,
        validate_by_name=False,
        serialize_by_alias=True,
        allow_inf_nan=False,
        ser_json_bytes="base64",
    )


class ApiResponse(BaseModel):
    model_config = ConfigDict(
        extra="ignore",
        strict=True,
        validate_by_alias=True,
        validate_by_name=True,
        serialize_by_alias=True,
        allow_inf_nan=False,
    )


def validate_response[Response](adapter: TypeAdapter[Response], payload: str | bytes) -> Response:
    """Client-side decoding ignores unknown response fields recursively."""
    return adapter.validate_json(
        payload, extra="ignore", context={"contract_direction": "response"}
    )
