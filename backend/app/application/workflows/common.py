import logging
from dataclasses import dataclass
from functools import wraps

from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime
from pydantic import ValidationError
from pydantic_core import PydanticSerializationError

from app.application.agents.common.validation import has_undeclared_fields
from app.application.ports import ContractError, ToolError, WorkflowPorts
from app.application.schemas.internal import (
    JobContext,
    WorkflowCancelled,
    WorkflowError,
    WorkflowFailed,
)
from app.domain.contract_types import JobStage
from app.domain.dto import StrictDTO

logger = logging.getLogger(__name__)

_ERROR_MESSAGES = {
    "MODEL_TIMEOUT": "模型请求超时。",
    "MODEL_UNAVAILABLE": "模型暂不可用。",
    "MODEL_OUTPUT_INVALID": "模型输出不符合任务契约。",
    "BUDGET_EXCEEDED": "超过本次任务预算。",
    "INSUFFICIENT_EVIDENCE": "本次任务缺少有效证据。",
    "INVALID_SOURCE": "本次任务的引用来源无效。",
    "PDF_PARSE_FAILED": "无法解析本次资料。",
    "EMBEDDING_FAILED": "本次资料的切片或向量化失败。",
    "INPUT_CHANGED": "任务输入或执行资格已变化。",
    "MODEL_CONSENT_REQUIRED": "本次模型调用需要授权。",
    "MODEL_CONSENT_REVOKED": "本次模型授权已撤销。",
    "JOB_CANCELLED": "任务已取消。",
    "INTERNAL_ERROR": "工作流执行失败。",
}


class WorkflowIssue(ContractError):
    """An application-generated error whose fixed message is safe to return."""


class StageFailure(Exception):
    def __init__(self, stage: JobStage, error: Exception) -> None:
        super().__init__(stage)
        self.stage = stage
        self.error = error


@dataclass(frozen=True, repr=False)
class WorkflowContext:
    ctx: JobContext
    ports: WorkflowPorts

    async def check_job(self) -> None:
        await self.ports.checkpoints.check_job(self.ctx)
        if self.ctx.cancel_requested:
            raise WorkflowIssue("JOB_CANCELLED", "任务已取消。")


def strict_dto[DTO: StrictDTO](
    value: object, expected: type[DTO], *, error_code: str = "INTERNAL_ERROR"
) -> DTO:
    if type(value) is expected:
        try:
            payload = value.model_dump_json(warnings="error")
            if not has_undeclared_fields(value):
                return expected.model_validate_json(payload, strict=True)
        except (ValidationError, PydanticSerializationError):
            pass
    raise WorkflowIssue(error_code, "工作流数据不符合类型契约。")


def failed_result(stage: JobStage, error: Exception) -> WorkflowFailed | WorkflowCancelled:
    code = "INTERNAL_ERROR"
    message = _ERROR_MESSAGES[code]
    retryable = False
    details = {}
    if isinstance(error, (ContractError, ToolError)) and error.code in _ERROR_MESSAGES:
        code = error.code
        message = error.message if isinstance(error, WorkflowIssue) else _ERROR_MESSAGES[code]
        retryable = error.retryable is True and code != "JOB_CANCELLED"
        if isinstance(error, ContractError) and isinstance(error.details, dict):
            if (
                stage == "extract_knowledge"
                and code == "MODEL_OUTPUT_INVALID"
                and error.details.get("reason") == "knowledge_truncated"
            ):
                message = "知识点提取结果超出长度限制，请重试或拆分资料。"
            if (
                stage == "generate_tasks"
                and code == "MODEL_OUTPUT_INVALID"
                and error.details.get("reason") == "planning_truncated"
            ):
                message = "模型输出的计划任务超过长度限制，请缩小本次计划的课程范围后重试。"
            if (
                stage == "generate_questions"
                and code == "MODEL_OUTPUT_INVALID"
                and error.details.get("reason") == "assessment_truncated"
            ):
                message = "模型输出的测验题目超过长度限制，请重试或减少本次题量。"
            if stage == "generate_tasks" and code == "MODEL_OUTPUT_INVALID":
                if error.details.get("reason") == "planning_missing_coverage":
                    message = "模型生成的任务遗漏了必复习知识点，计划未进入排程。"
                elif error.details.get("reason") == "planning_too_many_tasks":
                    message = "模型生成的复习任务过多，计划未进入排程。"
                elif error.details.get("reason") == "planning_unknown_point":
                    message = "任务引用了复习范围外的知识点，计划未进入排程。"
                elif error.details.get("reason") == "planning_wrong_course":
                    message = "任务与知识点所属课程不匹配，计划未进入排程。"
            details = {
                key: value
                for key in ("expected", "actual", "retry_after_seconds")
                if type(value := error.details.get(key)) is int and value >= 0
            }
    elif not isinstance(error, (ContractError, ToolError)):
        logger.error("workflow_stage_failed stage=%s error_type=%s", stage, type(error).__name__)

    wrapped = WorkflowError(
        code=code, stage=stage, message=message, retryable=retryable, details=details
    )
    if code == "JOB_CANCELLED":
        return WorkflowCancelled(status="cancelled", result=None, error=wrapped)
    return WorkflowFailed(status="failed", result=None, error=wrapped)


def _guard(stage, operation):
    @wraps(operation)
    async def guarded(state, runtime: Runtime[WorkflowContext]):
        try:
            await runtime.context.check_job()
            return await operation(state, runtime)
        except Exception as error:
            raise StageFailure(stage, error) from error

    return guarded


def compile_workflow(state_schema, steps):
    graph = StateGraph(state_schema, context_schema=WorkflowContext)
    previous = START
    for stage, operation in steps:
        graph.add_node(stage, _guard(stage, operation))
        graph.add_edge(previous, stage)
        previous = stage
    graph.add_edge(previous, END)
    return graph.compile()
