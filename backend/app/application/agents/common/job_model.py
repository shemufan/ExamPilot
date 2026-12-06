from dataclasses import dataclass

from app.application.errors import ContractError
from app.application.ports.contracts import ModelPort
from app.application.schemas.internal import JobContext, ModelRequest, ModelResponse


@dataclass(frozen=True, repr=False)
class JobBoundModelPort:
    """Carry a trusted job context through an Agent's existing ModelPort parameter."""

    ctx: JobContext
    model: ModelPort

    async def generate_structured(self, ctx: JobContext, request: ModelRequest) -> ModelResponse:
        if ctx is not self.ctx:
            raise ContractError("INTERNAL_ERROR", "模型调用的任务上下文与绑定不一致。")
        return await self.model.generate_structured(self.ctx, request)
