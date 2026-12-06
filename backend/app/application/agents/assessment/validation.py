from collections import Counter

from pydantic import ValidationError
from pydantic_core import PydanticSerializationError

from app.application.agents.common import require_allowed_refs, require_exact_count
from app.application.agents.common.validation import has_undeclared_fields
from app.application.errors import ContractError
from app.application.schemas.agent import AssessmentInput, AssessmentOutput


def validate_batch(value: AssessmentInput) -> AssessmentInput:
    if type(value) is AssessmentInput:
        try:
            payload = value.model_dump_json(warnings="error")
            if not has_undeclared_fields(value):
                batch = AssessmentInput.model_validate_json(payload, strict=True)
                if all(chunk.text.strip() for chunk in batch.evidence_chunks):
                    return batch
        except (ValidationError, PydanticSerializationError):
            pass
    raise ContractError("INVALID_INPUT", "测验生成批次不符合输入契约。")


def direct_sources_by_point(batch: AssessmentInput, evidence_ids: set[str]) -> dict[str, list[str]]:
    sources = {
        point.knowledge_point_id: [
            source for source in point.source_chunk_ids if source in evidence_ids
        ]
        for point in batch.knowledge_points
    }
    if not all(sources.values()):
        raise ContractError("INSUFFICIENT_EVIDENCE", "本批存在缺少直接来源的考点。")
    return sources


def validate_questions(
    batch: AssessmentInput,
    output: AssessmentOutput,
    evidence_ids: set[str],
    direct_sources: dict[str, list[str]],
) -> None:
    require_exact_count(len(output.questions), expected=batch.question_count)
    expected = {item.knowledge_point_id: item.count for item in batch.question_allocations}
    actual = Counter(question.knowledge_point_id for question in output.questions)
    if actual != expected:
        raise ContractError("MODEL_OUTPUT_INVALID", "生成题目与本批考点配额不符。")

    for question in output.questions:
        require_allowed_refs(question.source_chunk_ids, evidence_ids)
        direct = direct_sources[question.knowledge_point_id]
        if not any(source in direct for source in question.source_chunk_ids):
            raise ContractError("INVALID_SOURCE", "生成题目缺少所属考点的直接来源。")
