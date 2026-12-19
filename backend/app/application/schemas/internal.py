"""Worker, tool and model handoff contracts; no runtime adapters."""

from typing import Annotated, Literal, Self

from pydantic import ConfigDict, Field, model_validator

from app.application.schemas.agent.assessment import (
    AssessmentOutput,
    ValidatedQuestion,
)
from app.application.schemas.agent.common import EvidenceChunk
from app.application.schemas.agent.knowledge import KnowledgeOutput
from app.application.schemas.agent.planning import PlanningOutput
from app.application.schemas.agent.question import QuestionOutput
from app.domain.contract_types import (
    AssessmentKind,
    Identifier,
    JobErrorCode,
    JobKind,
    JobStage,
    JsonDetails,
    QuestionText,
    ReasonText,
    Revision,
    ShortText,
    Timestamp,
)
from app.domain.dto import StrictDTO, UniqueIds


class JobContext(StrictDTO):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)
    job_id: Identifier
    user_id: Identifier
    kind: JobKind
    allowed_course_ids: Annotated[UniqueIds, Field(min_length=1, max_length=10)]
    allowed_material_id: Identifier | None
    consent_id: Identifier
    input_revision: Revision
    generation: Annotated[int, Field(ge=1)]
    attempt: Annotated[int, Field(ge=1, le=3)]
    lease_owner: Identifier
    schema_version: Literal["1.0"]
    budget_micros: Annotated[int, Field(ge=0)]
    spent_micros: Annotated[int, Field(ge=0)]
    cancel_requested: bool

    @model_validator(mode="after")
    def material_scope(self) -> Self:
        if self.kind != "material_processing" and self.allowed_material_id is not None:
            raise ValueError("Only material processing may carry an allowed material ID")
        return self


class SearchCourseChunksParams(StrictDTO):
    course_id: Identifier
    query: QuestionText
    top_k: Annotated[int, Field(ge=1, le=10)] = 5


class ResolveSourceParams(StrictDTO):
    chunk_id: Identifier


class SearchChunk(EvidenceChunk):
    score: Annotated[float, Field(ge=-1, le=1)]


class SearchResult(StrictDTO):
    items: list[SearchChunk]
    total: Annotated[int, Field(ge=0)]

    @model_validator(mode="after")
    def result_count(self) -> Self:
        if self.total != len(self.items):
            raise ValueError("Search total must equal the returned result count")
        return self


class ParsedPage(StrictDTO):
    page: Annotated[int, Field(ge=1, le=50)]
    text: Annotated[str, Field(min_length=1)]


class ParsedMaterial(StrictDTO):
    material_id: Identifier
    material_revision: Revision
    page_count: Annotated[int, Field(ge=1, le=50)]
    pages: list[ParsedPage]
    unparsed_pages: Annotated[
        list[Annotated[int, Field(ge=1, le=50)]], Field(json_schema_extra={"uniqueItems": True})
    ]

    @model_validator(mode="after")
    def page_partition(self) -> Self:
        parsed = [page.page for page in self.pages]
        all_pages = parsed + self.unparsed_pages
        if not parsed or sorted(all_pages) != list(range(1, self.page_count + 1)):
            raise ValueError("Parsed and unparsed pages must partition the physical PDF")
        return self


class EmbeddedMaterial(StrictDTO):
    material_id: Identifier
    material_revision: Revision
    chunks: list[EvidenceChunk]
    unparsed_pages: list[Annotated[int, Field(ge=1, le=50)]]


class NormalizedPoint(StrictDTO):
    knowledge_point_id: Identifier
    title: ShortText
    chapter: ShortText
    description: ReasonText
    source_chunk_ids: Annotated[UniqueIds, Field(min_length=1)]


class NormalizedKnowledge(StrictDTO):
    material_id: Identifier
    material_revision: Revision
    knowledge_points: list[NormalizedPoint]


class ValidatedAssessment(StrictDTO):
    course_id: Identifier
    kind: AssessmentKind
    question_count: Annotated[int, Field(ge=1, le=20)]
    questions: Annotated[list[ValidatedQuestion], Field(min_length=1, max_length=20)]

    @model_validator(mode="after")
    def complete_question_count(self) -> Self:
        if len(self.questions) != self.question_count:
            raise ValueError("Validated assessment must contain the complete question count")
        keys = [question.question_id for question in self.questions]
        if len(keys) != len(set(keys)):
            raise ValueError("Question IDs must be unique")
        return self


class Checkpoint(StrictDTO):
    stage: JobStage
    input_hash: Annotated[str, Field(pattern="^[0-9a-f]{64}$")]
    payload_ref: Annotated[str, Field(min_length=1)]
    completed_at: Timestamp
    generation: Annotated[int, Field(ge=1)]


class MaterialResult(StrictDTO):
    type: Literal["material"]
    material_id: Identifier
    unparsed_pages: list[Annotated[int, Field(ge=1, le=50)]]


class AssessmentResult(StrictDTO):
    type: Literal["assessment"]
    assessment_id: Identifier


class PlanDraftResult(StrictDTO):
    type: Literal["plan_draft"]
    draft_id: Identifier
    revision: Revision


class CourseQuestionResult(StrictDTO):
    type: Literal["course_question"]
    question_id: Identifier


type PublicationResult = Annotated[
    MaterialResult | AssessmentResult | PlanDraftResult | CourseQuestionResult,
    Field(discriminator="type"),
]


class ModelMessage(StrictDTO):
    role: Literal["system", "user"]
    content: Annotated[str, Field(min_length=1)]


class ModelRequest(StrictDTO):
    output_schema_name: Literal[
        "KnowledgeOutput", "AssessmentOutput", "PlanningOutput", "QuestionOutput"
    ]
    schema_version: Literal["1.0"]
    messages: Annotated[list[ModelMessage], Field(min_length=1)]
    allowed_tools: Annotated[
        list[Literal["searchCourseChunks", "resolveSource"]], Field(max_length=2)
    ]
    temperature: Annotated[float, Field(ge=0.2, le=0.2)] = 0.2
    max_output_tokens: Annotated[int, Field(ge=1, le=16384)] = 2048
    timeout_seconds: Literal[30, 60] = 30

    @model_validator(mode="after")
    def token_limit(self) -> Self:
        limits = {
            "KnowledgeOutput": 16384,
            "AssessmentOutput": 16384,
            "PlanningOutput": 16384,
            "QuestionOutput": 2048,
        }
        if self.max_output_tokens > limits[self.output_schema_name]:
            raise ValueError("Model output budget exceeds the schema-specific limit")
        if self.timeout_seconds == 60 and self.output_schema_name not in {
            "KnowledgeOutput",
            "AssessmentOutput",
            "PlanningOutput",
        }:
            raise ValueError(
                "A 60-second timeout is limited to knowledge extraction, "
                "assessment generation, and planning"
            )
        if len(self.allowed_tools) != len(set(self.allowed_tools)):
            raise ValueError("Duplicate tool whitelist entries")
        return self


class ModelUsage(StrictDTO):
    input_tokens: Annotated[int, Field(ge=0)]
    output_tokens: Annotated[int, Field(ge=0)]


type AgentOutput = KnowledgeOutput | AssessmentOutput | PlanningOutput | QuestionOutput


class ModelResponse(StrictDTO):
    model_id: Annotated[str, Field(min_length=1)]
    output: AgentOutput
    usage: ModelUsage
    latency_ms: Annotated[int, Field(ge=0)]
    cost_micros: Annotated[int, Field(ge=0)]


class MaterialWorkflowRequest(StrictDTO):
    kind: Literal["material_processing"]
    material_id: Identifier
    material_revision: Revision


class AssessmentWorkflowRequest(StrictDTO):
    kind: Literal["assessment_generation"]
    course_id: Identifier
    knowledge_point_ids: UniqueIds
    question_count: Annotated[int, Field(ge=1, le=20)]
    assessment_kind: AssessmentKind


class InitialPlanWorkflowRequest(StrictDTO):
    kind: Literal["plan_generation"]
    course_ids: Annotated[UniqueIds, Field(min_length=1, max_length=10)]
    base_plan_version_id: None
    mode: Literal["initial"]


class ReplanWorkflowRequest(StrictDTO):
    kind: Literal["replan"]
    course_ids: Annotated[UniqueIds, Field(min_length=1, max_length=10)]
    base_plan_version_id: Identifier
    mode: Literal["replan"]


class QuestionWorkflowRequest(StrictDTO):
    kind: Literal["course_question"]
    course_id: Identifier
    question: QuestionText


type WorkflowRequest = Annotated[
    MaterialWorkflowRequest
    | AssessmentWorkflowRequest
    | InitialPlanWorkflowRequest
    | ReplanWorkflowRequest
    | QuestionWorkflowRequest,
    Field(discriminator="kind"),
]


class WorkflowError(StrictDTO):
    code: JobErrorCode
    stage: JobStage
    message: ReasonText
    retryable: bool
    details: JsonDetails


class WorkflowSucceeded(StrictDTO):
    status: Literal["succeeded"]
    result: PublicationResult
    error: None


class WorkflowFailed(StrictDTO):
    status: Literal["failed"]
    result: None
    error: WorkflowError


class WorkflowCancelled(StrictDTO):
    status: Literal["cancelled"]
    result: None
    error: WorkflowError


type WorkflowResult = Annotated[
    WorkflowSucceeded | WorkflowFailed | WorkflowCancelled, Field(discriminator="status")
]
