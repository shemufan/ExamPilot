"""knowledge Agent placeholder owned by 佘沐繁; DTO and port definitions follow contract §6–7."""

from app.application.ports.contracts import ModelPort, ReadTools
from app.application.schemas.agent import KnowledgeInput, KnowledgeOutput


async def generate_knowledge(
    input: KnowledgeInput, tools: ReadTools, model: ModelPort
) -> KnowledgeOutput:
    """Accept the future contract DTO; no prompt, model call or generated result exists yet."""
    raise NotImplementedError("knowledge Agent 尚未实现，由佘沐繁继续开发。")
