"""Optional workflow-local handoffs awaiting production adapter integration."""

from dataclasses import dataclass
from typing import Protocol, runtime_checkable

from app.application.schemas.agent import (
    AssessmentInput,
    AssessmentOutput,
    KnowledgeOutput,
    PlanningInput,
    PlanningOutput,
    QuestionOutput,
)
from app.application.schemas.agent.assessment import QuestionAllocation
from app.application.schemas.internal import (
    Checkpoint,
    EmbeddedMaterial,
    JobContext,
    ParsedMaterial,
)
from app.domain.contract_types import AssessmentKind, JobStage

type StagePayload = (
    ParsedMaterial
    | EmbeddedMaterial
    | KnowledgeOutput
    | AssessmentOutput
    | PlanningOutput
    | QuestionOutput
)


@dataclass(frozen=True, repr=False)
class AssessmentBatchPlan:
    allocations: tuple[QuestionAllocation, ...]
    batches: tuple[AssessmentInput, ...]


@runtime_checkable
class AssessmentBatchLoader(Protocol):
    async def load_assessment_batches(
        self,
        ctx: JobContext,
        course_id: str,
        knowledge_point_ids: list[str],
        question_count: int,
        kind: AssessmentKind,
    ) -> AssessmentBatchPlan: ...


@dataclass(frozen=True, repr=False)
class ReplanningSnapshot:
    snapshot: PlanningInput
    allowed_new_knowledge_point_ids: frozenset[str]


@runtime_checkable
class ReplanningSnapshotLoader(Protocol):
    async def load_replanning_snapshot(
        self, ctx: JobContext, course_ids: list[str], base_plan_version_id: str
    ) -> ReplanningSnapshot: ...


@runtime_checkable
class StagePayloadStore(Protocol):
    async def store_stage_payload(
        self, ctx: JobContext, stage: JobStage, input_hash: str, payload: StagePayload
    ) -> str: ...

    async def load_stage_payload(
        self, ctx: JobContext, checkpoint: Checkpoint
    ) -> StagePayload | None: ...
