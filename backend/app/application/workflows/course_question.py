from typing import TypedDict

from langgraph.runtime import Runtime

from app.application.agents.common import JobBoundModelPort
from app.application.agents.knowledge.question import (
    answer_question,
    sanitize_answer_output,
    validate_answer,
)
from app.application.schemas.agent import QuestionInput, QuestionOutput
from app.application.schemas.internal import CourseQuestionResult, QuestionWorkflowRequest

from .checkpoints import checkpointed
from .common import WorkflowContext, WorkflowIssue, compile_workflow, strict_dto


class QuestionState(TypedDict, total=False):
    request: QuestionWorkflowRequest
    evidence_input: QuestionInput
    answer: QuestionOutput
    result: CourseQuestionResult


async def load_scope(state: QuestionState, runtime: Runtime[WorkflowContext]):
    question = state["request"].question
    if not question.strip() or "\x00" in question:
        raise WorkflowIssue("INTERNAL_ERROR", "任务没有可处理的问题。")
    return {}


async def retrieve(state: QuestionState, runtime: Runtime[WorkflowContext]):
    run = runtime.context
    request = state["request"]
    value = await run.ports.data.load_question_input(run.ctx, request.course_id, request.question)
    result = strict_dto(value, QuestionInput)
    if (
        result.course_id != request.course_id
        or result.question != request.question
        or (result.evidence_chunks and not result.material_available)
    ):
        raise WorkflowIssue("INPUT_CHANGED", "答疑检索输入与任务不一致。")
    return {"evidence_input": result}


async def generate_answer(state: QuestionState, runtime: Runtime[WorkflowContext]):
    run = runtime.context
    input = state["evidence_input"]
    model = JobBoundModelPort(run.ctx, run.ports.model)

    async def generate() -> QuestionOutput:
        return await answer_question(input, run.ports.tools, model)

    output = await checkpointed(
        run,
        "generate_answer",
        input.model_dump(mode="json"),
        operation=generate,
        validate=lambda value: strict_dto(value, QuestionOutput, error_code="MODEL_OUTPUT_INVALID"),
        validate_restored=lambda value: validate_answer(input, value),
    )
    return {"answer": output}


async def validate_sources(state: QuestionState, runtime: Runtime[WorkflowContext]):
    answer = sanitize_answer_output(state["evidence_input"], state["answer"])
    validate_answer(state["evidence_input"], answer)
    return {"answer": answer}


async def publish(state: QuestionState, runtime: Runtime[WorkflowContext]):
    run = runtime.context
    result = await run.ports.publication.publish_question_result(
        run.ctx, state["evidence_input"], state["answer"]
    )
    return {"result": strict_dto(result, CourseQuestionResult)}


question_graph = compile_workflow(
    QuestionState,
    (
        ("load_scope", load_scope),
        ("retrieve", retrieve),
        ("generate_answer", generate_answer),
        ("validate_sources", validate_sources),
        ("publish", publish),
    ),
)
