from collections import Counter
from functools import partial
from typing import TypedDict

from langgraph.runtime import Runtime

from app.application.agents import generate_assessment
from app.application.agents.assessment.validation import (
    direct_sources_by_point,
    validate_batch,
)
from app.application.agents.assessment.validation import (
    validate_questions as validate_batch_questions,
)
from app.application.agents.common import JobBoundModelPort
from app.application.schemas.agent import AssessmentInput, AssessmentOutput
from app.application.schemas.agent.assessment import QuestionAllocation
from app.application.schemas.internal import (
    AssessmentResult,
    AssessmentWorkflowRequest,
    ValidatedAssessment,
)

from .capabilities import AssessmentBatchLoader, AssessmentBatchPlan
from .checkpoints import checkpointed
from .common import WorkflowContext, WorkflowIssue, compile_workflow, strict_dto


class AssessmentState(TypedDict, total=False):
    request: AssessmentWorkflowRequest
    plan: AssessmentBatchPlan
    inputs: list[AssessmentInput]
    outputs: list[AssessmentOutput]
    validated: ValidatedAssessment
    result: AssessmentResult


async def load_scope(state: AssessmentState, runtime: Runtime[WorkflowContext]):
    run = runtime.context
    data = run.ports.data
    request = state["request"]
    args = (
        run.ctx,
        request.course_id,
        request.knowledge_point_ids,
        request.question_count,
        request.assessment_kind,
    )
    if isinstance(data, AssessmentBatchLoader):
        plan = await data.load_assessment_batches(*args)
        await run.check_job()
        if not isinstance(plan, AssessmentBatchPlan):
            raise WorkflowIssue("INTERNAL_ERROR", "测验批次端口没有提供可信整卷配额。")
    else:
        if request.question_count > 10:
            raise WorkflowIssue("INTERNAL_ERROR", "本次测验需要尚未接入的整卷多批加载能力。")
        batch = await data.load_assessment_input(*args)
        await run.check_job()
        batch = validate_batch(batch)
        plan = AssessmentBatchPlan(tuple(batch.question_allocations), (batch,))
    return {"plan": plan}


def _expected_counts(plan: AssessmentBatchPlan) -> dict[str, int]:
    return {item.knowledge_point_id: item.count for item in plan.allocations}


async def retrieve(state: AssessmentState, runtime: Runtime[WorkflowContext]):
    request = state["request"]
    plan = state["plan"]
    allocations = tuple(strict_dto(item, QuestionAllocation) for item in plan.allocations)
    expected = {item.knowledge_point_id: item.count for item in allocations}
    if (
        len(expected) != len(allocations)
        or sum(expected.values()) != request.question_count
        or (
            request.knowledge_point_ids
            and tuple(expected) != tuple(request.knowledge_point_ids[: request.question_count])
        )
    ):
        raise WorkflowIssue("INTERNAL_ERROR", "权威整卷配额与测验请求范围或题量不一致。")

    batches = [validate_batch(batch) for batch in plan.batches]
    total: Counter[str] = Counter()
    for batch in batches:
        if batch.course_id != request.course_id or batch.kind != request.assessment_kind:
            raise WorkflowIssue("INPUT_CHANGED", "测验批次与当前课程或测验模式不一致。")
        direct_sources_by_point(batch, {chunk.chunk_id for chunk in batch.evidence_chunks})
        total.update({item.knowledge_point_id: item.count for item in batch.question_allocations})

    if total != expected:
        raise WorkflowIssue("INTERNAL_ERROR", "各批次题量与权威整卷配额不一致。")
    return {"plan": AssessmentBatchPlan(allocations, tuple(batches)), "inputs": batches}


async def generate_questions(state: AssessmentState, runtime: Runtime[WorkflowContext]):
    run = runtime.context
    model = JobBoundModelPort(run.ctx, run.ports.model)
    outputs = []
    for index, batch in enumerate(state["inputs"]):
        output = await checkpointed(
            run,
            "generate_questions",
            {"batch_index": index, "batch": batch.model_dump(mode="json")},
            operation=partial(generate_assessment, batch, run.ports.tools, model),
            validate=partial(strict_dto, expected=AssessmentOutput),
            validate_restored=partial(_check_assessment_batch, batch=batch),
        )
        outputs.append(output)
    return {"outputs": outputs}


def _check_assessment_batch(output: AssessmentOutput, batch: AssessmentInput) -> None:
    evidence_ids = {chunk.chunk_id for chunk in batch.evidence_chunks}
    direct_sources = direct_sources_by_point(batch, evidence_ids)
    validate_batch_questions(batch, output, evidence_ids, direct_sources)


async def validate_questions(state: AssessmentState, runtime: Runtime[WorkflowContext]):
    run = runtime.context
    request = state["request"]
    expected = _expected_counts(state["plan"])
    questions = [question for output in state["outputs"] for question in output.questions]
    stems = {" ".join(question.stem.split()).casefold() for question in questions}
    if (
        len(questions) != request.question_count
        or len(stems) != len(questions)
        or Counter(question.knowledge_point_id for question in questions) != expected
    ):
        raise WorkflowIssue("MODEL_OUTPUT_INVALID", "整卷题干重复或题量配额不完整。")

    validated = await run.ports.data.validate_assessment(run.ctx, state["inputs"], state["outputs"])
    await run.check_job()
    validated = strict_dto(validated, ValidatedAssessment)
    saved_stems = {" ".join(question.stem.split()).casefold() for question in validated.questions}
    if (
        validated.course_id != request.course_id
        or validated.kind != request.assessment_kind
        or validated.question_count != request.question_count
        or saved_stems != stems
        or Counter(question.knowledge_point_id for question in validated.questions) != expected
    ):
        raise WorkflowIssue("INTERNAL_ERROR", "整卷校验结果与已生成的测验批次不一致。")
    return {"validated": validated}


async def publish(state: AssessmentState, runtime: Runtime[WorkflowContext]):
    run = runtime.context
    result = await run.ports.publication.publish_assessment(run.ctx, state["validated"])
    return {"result": strict_dto(result, AssessmentResult)}


assessment_graph = compile_workflow(
    AssessmentState,
    (
        ("load_scope", load_scope),
        ("retrieve", retrieve),
        ("generate_questions", generate_questions),
        ("validate_questions", validate_questions),
        ("publish", publish),
    ),
)
