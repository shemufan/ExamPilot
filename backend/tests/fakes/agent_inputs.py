import re
from pathlib import Path

from app.application.schemas.agent import AssessmentInput, KnowledgeInput, PlanningInput
from app.application.schemas.internal import JobContext


def knowledge_batch() -> KnowledgeInput:
    return KnowledgeInput.model_validate(
        {
            "schema_version": "1.0",
            "course_id": "course_01",
            "material_id": "material_01",
            "material_revision": 1,
            "batch_index": 0,
            "batch_count": 2,
            "page_chunks": [
                {
                    "chunk_id": "chunk_z",
                    "material_id": "material_01",
                    "page": 12,
                    "text": "第三章 进程调度。轮转调度使用固定时间片。",
                }
            ],
        }
    )


def knowledge_context() -> JobContext:
    return JobContext(
        job_id="material_job",
        user_id="test_user",
        kind="material_processing",
        allowed_course_ids=["course_01"],
        allowed_material_id="material_01",
        consent_id="test_consent",
        input_revision=1,
        generation=1,
        attempt=1,
        lease_owner="test_worker",
        schema_version="1.0",
        budget_micros=1_000_000,
        spent_micros=0,
        cancel_requested=False,
    )


def assessment_batch() -> AssessmentInput:
    return AssessmentInput.model_validate(
        {
            "schema_version": "1.0",
            "course_id": "course_01",
            "kind": "diagnostic",
            "question_count": 3,
            "knowledge_points": [
                {
                    "knowledge_point_id": key,
                    "course_id": "course_01",
                    "title": title,
                    "chapter": "第三章 进程调度",
                    "description": text,
                    "source_chunk_ids": sources,
                    "origin": origin,
                    "included": True,
                }
                for key, title, text, sources, origin in (
                    (
                        "point_a",
                        "时间片轮转",
                        "使用固定时间片。",
                        ["unloaded_source", "chunk_a"],
                        "generated",
                    ),
                    ("point_b", "先来先服务", "按到达顺序调度。", ["chunk_b"], "manual"),
                )
            ],
            "evidence_chunks": [
                {"chunk_id": key, "material_id": material, "page": page, "text": text}
                for key, material, page, text in (
                    ("chunk_a", "material_01", 4, "时间片耗尽的未完成进程回到就绪队列末尾。"),
                    ("chunk_b", "material_02", 1, "先来先服务按进程进入就绪队列的顺序调度。"),
                    ("supplement", "material_02", 2, "调度过程使用就绪队列。"),
                )
            ],
            "question_allocations": [
                {"knowledge_point_id": "point_a", "count": 2},
                {"knowledge_point_id": "point_b", "count": 1},
            ],
        }
    )


def assessment_context() -> JobContext:
    return JobContext(
        job_id="diagnostic_job",
        user_id="test_student",
        kind="assessment_generation",
        allowed_course_ids=["course_01"],
        allowed_material_id=None,
        consent_id="test_consent",
        input_revision=1,
        generation=1,
        attempt=1,
        lease_owner="test_worker",
        schema_version="1.0",
        budget_micros=150_000,
        spent_micros=0,
        cancel_requested=False,
    )


def planning_context(snapshot: PlanningInput, **changes: object) -> JobContext:
    fields = {
        "job_id": "job_planning",
        "user_id": "test_student",
        "kind": "plan_generation" if snapshot.mode == "initial" else "replan",
        "allowed_course_ids": [course.course_id for course in snapshot.courses],
        "allowed_material_id": None,
        "consent_id": "test_consent",
        "input_revision": snapshot.input_revision,
        "generation": 1,
        "attempt": 1,
        "lease_owner": "test_worker",
        "schema_version": "1.0",
        "budget_micros": 500_000,
        "spent_micros": 0,
        "cancel_requested": False,
    }
    return JobContext.model_validate(fields | changes)


def planning_example_json() -> list[str]:
    spec = Path(__file__).resolve().parents[3] / "docs/development/interface-contracts.md"
    text = spec.read_text(encoding="utf-8")
    section = text.split("### 6.4 Planning Agent", 1)[1].split("### 6.5", 1)[0]
    return re.findall(r"```json\s*\n(.*?)```", section, re.DOTALL)
