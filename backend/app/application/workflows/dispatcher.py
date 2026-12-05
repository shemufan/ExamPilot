from app.application.ports.contracts import WorkflowPorts
from app.application.schemas.internal import JobContext, WorkflowRequest, WorkflowResult


async def run_workflow(
    ctx: JobContext, request: WorkflowRequest, ports: WorkflowPorts
) -> WorkflowResult:
    """Placeholder signature; typed WorkflowRequest/Ports/Result follow contract §7.5."""
    raise NotImplementedError("LangGraph 工作流尚未实现；不得登记或发布伪造的 Job 成功结果。")
