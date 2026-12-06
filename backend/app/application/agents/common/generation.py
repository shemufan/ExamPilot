from collections.abc import Callable
from typing import get_args

from pydantic import ValidationError
from pydantic_core import PydanticSerializationError

from app.application.errors import ContractError
from app.application.ports import ModelPort
from app.application.schemas.internal import AgentOutput, JobContext, ModelRequest

from .validation import validate_output


async def generate_typed[Output: AgentOutput](
    *,
    model: ModelPort,
    ctx: JobContext,
    request: ModelRequest,
    output_type: type[Output],
    validate_context: Callable[[Output], None] | None = None,
) -> Output:
    """Make one model call using the caller's JobContext and validate its candidate result."""
    try:
        checked_request = ModelRequest.model_validate(request.model_dump(warnings="error"))
    except (ValidationError, PydanticSerializationError):
        raise ContractError("INTERNAL_ERROR", "生成请求不符合模型契约。") from None

    if (
        output_type not in get_args(AgentOutput.__value__)
        or checked_request.output_schema_name != output_type.__name__
        or checked_request.schema_version != ctx.schema_version
    ):
        raise ContractError("INTERNAL_ERROR", "生成请求与 Agent 输出契约不匹配。")
    if checked_request.output_schema_name == "PlanningOutput" and checked_request.allowed_tools:
        raise ContractError("INTERNAL_ERROR", "规划请求的工具列表必须为空。")

    response = await model.generate_structured(ctx, checked_request)
    output = validate_output(response, output_type)
    if validate_context is not None:
        validate_context(output)
    return output
