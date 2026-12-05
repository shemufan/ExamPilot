"""assessment Agent placeholder owned by 佘沐繁; DTO and port definitions follow contract §6–7."""

from app.application.ports.contracts import ModelPort, ReadTools
from app.application.schemas.agent import AssessmentInput, AssessmentOutput


async def generate_assessment(
    input: AssessmentInput, tools: ReadTools, model: ModelPort
) -> AssessmentOutput:
    """Accept the future contract DTO; no prompt, model call or generated result exists yet."""
    raise NotImplementedError("assessment Agent 尚未实现，由佘沐繁继续开发。")
