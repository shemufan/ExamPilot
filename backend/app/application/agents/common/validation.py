from collections.abc import Collection, Set

from pydantic import BaseModel, ValidationError
from pydantic_core import PydanticSerializationError

from app.application.errors import ContractError
from app.application.schemas.internal import AgentOutput, ModelResponse


def validate_output[Output: AgentOutput](
    response: ModelResponse, output_type: type[Output]
) -> Output:
    output = getattr(response, "output", None) if isinstance(response, ModelResponse) else None
    if type(output) is output_type:
        try:
            payload = output.model_dump_json(warnings="error")
            if not _has_undeclared_fields(output):
                return output_type.model_validate_json(payload, strict=True)
        except (ValidationError, PydanticSerializationError):
            pass
    raise ContractError("MODEL_OUTPUT_INVALID", "模型输出不符合指定结构。")


def _has_undeclared_fields(value: object) -> bool:
    # Pydantic serialization can omit undeclared fields injected via an unchecked model copy.
    if isinstance(value, BaseModel):
        fields = vars(value)
        return bool(value.model_extra or fields.keys() - type(value).model_fields.keys()) or any(
            _has_undeclared_fields(field) for field in fields.values()
        )
    if isinstance(value, list):
        return any(_has_undeclared_fields(item) for item in value)
    return False


def require_allowed_refs(reference_ids: Collection[str], allowed_ids: Set[str]) -> None:
    """Require every reference to appear in the evidence scope supplied by the caller."""
    if any(reference not in allowed_ids for reference in reference_ids):
        raise ContractError("INVALID_SOURCE", "生成结果包含本次证据范围外的引用。")


def require_exact_count(actual: int, *, expected: int) -> None:
    if actual != expected:
        raise ContractError(
            "MODEL_OUTPUT_INVALID",
            "生成结果数量与要求不符。",
            details={"expected": expected, "actual": actual},
        )
