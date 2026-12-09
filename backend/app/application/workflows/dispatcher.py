from app.application.ports.contracts import WorkflowPorts
from app.application.schemas.internal import (
    AssessmentResult,
    AssessmentWorkflowRequest,
    CourseQuestionResult,
    InitialPlanWorkflowRequest,
    JobContext,
    MaterialResult,
    MaterialWorkflowRequest,
    PlanDraftResult,
    QuestionWorkflowRequest,
    ReplanWorkflowRequest,
    WorkflowRequest,
    WorkflowResult,
    WorkflowSucceeded,
)

from .common import StageFailure, WorkflowContext, WorkflowIssue, failed_result, strict_dto

_REQUEST_TYPES = {
    "material_processing": MaterialWorkflowRequest,
    "assessment_generation": AssessmentWorkflowRequest,
    "plan_generation": InitialPlanWorkflowRequest,
    "replan": ReplanWorkflowRequest,
    "course_question": QuestionWorkflowRequest,
}
_FIRST_STAGES = {
    "material_processing": "validate",
    "assessment_generation": "load_scope",
    "plan_generation": "load_snapshot",
    "replan": "load_snapshot",
    "course_question": "load_scope",
}


def _validate_request(ctx: JobContext, request: WorkflowRequest, kind: str) -> WorkflowRequest:
    expected = _REQUEST_TYPES.get(kind)
    if expected is None:
        raise WorkflowIssue("INTERNAL_ERROR", "工作流请求类型无效。")
    request = strict_dto(request, expected)
    if ctx.kind != request.kind:
        raise WorkflowIssue("INTERNAL_ERROR", "工作流类型与任务上下文不一致。")
    allowed_courses = set(ctx.allowed_course_ids)
    if isinstance(request, MaterialWorkflowRequest):
        in_scope = len(allowed_courses) == 1 and request.material_id == ctx.allowed_material_id
    elif isinstance(request, AssessmentWorkflowRequest):
        in_scope = request.course_id in allowed_courses
    elif isinstance(request, QuestionWorkflowRequest):
        in_scope = allowed_courses == {request.course_id}
    else:
        in_scope = allowed_courses.issuperset(request.course_ids)
    if not in_scope:
        raise WorkflowIssue("INTERNAL_ERROR", "工作流请求超出任务许可范围。")
    return request


def _route(request: WorkflowRequest):
    if isinstance(request, MaterialWorkflowRequest):
        from .material_processing import material_graph

        return material_graph, MaterialResult
    if isinstance(request, AssessmentWorkflowRequest):
        from .assessment_generation import assessment_graph

        return assessment_graph, AssessmentResult
    if isinstance(request, QuestionWorkflowRequest):
        from .course_question import question_graph

        return question_graph, CourseQuestionResult
    from .plan_generation import plan_graph

    return plan_graph, PlanDraftResult


async def run_workflow(
    ctx: JobContext, request: WorkflowRequest, ports: WorkflowPorts
) -> WorkflowResult:
    """Validate, dispatch and return a v2.0 workflow result."""
    stage = "validate"
    try:
        kind = getattr(request, "kind", None)
        if type(kind) is not str:
            raise WorkflowIssue("INTERNAL_ERROR", "工作流请求类型无效。")
        stage = _FIRST_STAGES.get(kind, stage)
        request = _validate_request(ctx, request, kind)
        context = WorkflowContext(ctx, ports)
        await context.check_job()
        graph, expected = _route(request)
        state = await graph.ainvoke({"request": request}, context=context)
        result = strict_dto(state.get("result"), expected)
        return WorkflowSucceeded(status="succeeded", result=result, error=None)
    except StageFailure as failure:
        return failed_result(failure.stage, failure.error)
    except Exception as error:
        return failed_result(stage, error)
