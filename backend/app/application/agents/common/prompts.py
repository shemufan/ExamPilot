from typing import get_args

from pydantic import ValidationError
from pydantic.main import IncEx
from pydantic_core import PydanticSerializationError

from app.application.errors import ContractError
from app.application.schemas.agent import (
    AssessmentInput,
    KnowledgeInput,
    PlanningInput,
    QuestionInput,
)
from app.application.schemas.internal import ModelMessage

type AgentInput = KnowledgeInput | AssessmentInput | PlanningInput | QuestionInput


def build_messages(
    *, system_instruction: str, agent_input: AgentInput, include: IncEx
) -> list[ModelMessage]:
    """Project selected Agent inputs into an untrusted user message after the fixed instruction."""
    if type(agent_input) not in get_args(AgentInput.__value__):
        raise ContractError("INTERNAL_ERROR", "提示消息需要受支持的 Agent 输入。")
    if include is None:
        raise ContractError("INTERNAL_ERROR", "提示消息需要明确选择业务字段。")

    try:
        return [
            ModelMessage(role="system", content=system_instruction),
            ModelMessage(
                role="user",
                content=agent_input.model_dump_json(include=include, warnings="error"),
            ),
        ]
    except (ValidationError, PydanticSerializationError):
        raise ContractError("INTERNAL_ERROR", "提示消息构造失败。") from None
