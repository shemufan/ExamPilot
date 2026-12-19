"""Typed ports from v2.0 §7; implementations must enforce trusted JobContext."""

from typing import Protocol, runtime_checkable

from app.application.schemas.agent import (
    AssessmentInput,
    AssessmentOutput,
    KnowledgeInput,
    KnowledgeOutput,
    PlanningInput,
    PlanningOutput,
    QuestionInput,
    QuestionOutput,
)
from app.application.schemas.agent.common import SourceRef
from app.application.schemas.internal import (
    AssessmentResult,
    Checkpoint,
    CourseQuestionResult,
    EmbeddedMaterial,
    JobContext,
    MaterialResult,
    ModelRequest,
    ModelResponse,
    NormalizedKnowledge,
    ParsedMaterial,
    PlanDraftResult,
    SearchResult,
    ValidatedAssessment,
    WorkflowRequest,
    WorkflowResult,
)
from app.domain.scheduling.schemas import (
    Placement,
    ScheduleInput,
    ScheduleResult,
    ValidationResult,
)


@runtime_checkable
class DataPort(Protocol):
    async def parse_material(
        self, ctx: JobContext, material_id: str, material_revision: int
    ) -> ParsedMaterial: ...
    async def embed_pages(self, ctx: JobContext, parsed: ParsedMaterial) -> EmbeddedMaterial: ...
    async def load_material_pages(self, ctx: JobContext, material_id: str) -> ParsedMaterial: ...
    async def load_assessment_input(
        self,
        ctx: JobContext,
        course_id: str,
        knowledge_point_ids: list[str],
        question_count: int,
        kind: str,
    ) -> AssessmentInput: ...
    async def load_planning_input(
        self,
        ctx: JobContext,
        course_ids: list[str],
        base_plan_version_id: str | None,
        mode: str,
    ) -> PlanningInput: ...
    async def load_question_input(
        self,
        ctx: JobContext,
        course_id: str,
        question: str,
    ) -> QuestionInput: ...
    async def normalize_knowledge(
        self,
        ctx: JobContext,
        inputs: list[KnowledgeInput],
        outputs: list[KnowledgeOutput],
    ) -> NormalizedKnowledge: ...
    async def validate_assessment(
        self,
        ctx: JobContext,
        inputs: list[AssessmentInput],
        outputs: list[AssessmentOutput],
    ) -> ValidatedAssessment: ...
    async def normalize_plan(
        self,
        ctx: JobContext,
        input: PlanningInput,
        output: PlanningOutput,
    ) -> ScheduleInput: ...


@runtime_checkable
class ReadTools(Protocol):
    async def search_course_chunks(
        self,
        ctx: JobContext,
        course_id: str,
        query: str,
        top_k: int = 5,
    ) -> SearchResult: ...
    async def resolve_source(self, ctx: JobContext, chunk_id: str) -> SourceRef: ...


@runtime_checkable
class BoundReadTools(Protocol):
    async def search_course_chunks(
        self,
        course_id: str,
        query: str,
        top_k: int = 5,
    ) -> SearchResult: ...
    async def resolve_source(self, chunk_id: str) -> SourceRef: ...


@runtime_checkable
class ModelPort(Protocol):
    async def generate_structured(
        self,
        ctx: JobContext,
        request: ModelRequest,
    ) -> ModelResponse: ...


@runtime_checkable
class SchedulerPort(Protocol):
    def schedule_tasks(self, input: ScheduleInput) -> ScheduleResult: ...
    def validate_schedule(
        self,
        input: ScheduleInput,
        placements: list[Placement],
    ) -> ValidationResult: ...


@runtime_checkable
class PublicationPort(Protocol):
    async def publish_material_result(
        self,
        ctx: JobContext,
        normalized: NormalizedKnowledge,
    ) -> MaterialResult: ...
    async def publish_assessment(
        self,
        ctx: JobContext,
        validated: ValidatedAssessment,
    ) -> AssessmentResult: ...
    async def save_plan_draft(
        self,
        ctx: JobContext,
        input: ScheduleInput,
        result: ScheduleResult,
        adjustment_reason: str | None,
        *,
        strategy_summary: str | None = None,
        thinking_steps: list[str] | None = None,
    ) -> PlanDraftResult: ...
    async def publish_question_result(
        self,
        ctx: JobContext,
        input: QuestionInput,
        output: QuestionOutput,
    ) -> CourseQuestionResult: ...


@runtime_checkable
class CheckpointPort(Protocol):
    async def load_checkpoint(
        self,
        ctx: JobContext,
        stage: str,
        input_hash: str,
    ) -> Checkpoint | None: ...
    async def save_checkpoint(self, ctx: JobContext, checkpoint: Checkpoint) -> None: ...
    async def check_job(self, ctx: JobContext) -> None: ...


@runtime_checkable
class WorkflowPorts(Protocol):
    data: DataPort
    tools: ReadTools
    model: ModelPort
    scheduler: SchedulerPort
    publication: PublicationPort
    checkpoints: CheckpointPort


@runtime_checkable
class WorkflowRunner(Protocol):
    async def __call__(
        self,
        ctx: JobContext,
        request: WorkflowRequest,
        ports: WorkflowPorts,
    ) -> WorkflowResult: ...
