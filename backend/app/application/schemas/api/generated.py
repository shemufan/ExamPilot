"""HTTP API request/response DTOs derived from contracts/openapi.yaml."""

from typing import Annotated, Literal

from pydantic import AfterValidator, Field
from pydantic.experimental.missing_sentinel import MISSING

from app.application.schemas.api.base import ApiRequest, ApiResponse
from app.domain.contract_types import (
    AssessmentKind,
    AssessmentStatus,
    ConsentPurpose,
    ConsentStatus,
    DailyMinutes,
    DataCategory,
    DescriptionText,
    DiagnosticDecision,
    ExecutionState,
    Feasibility,
    HttpErrorCode,
    IdempotencyKey,
    Identifier,
    InitialRevision,
    JobErrorCode,
    JobKind,
    JobStage,
    JobStatus,
    JsonDetails,
    KnowledgeOrigin,
    LocalDate,
    MaterialStatus,
    Minutes,
    MinuteTimestamp,
    Nickname,
    OptionId,
    OptionText,
    Password,
    PlanDraftStatus,
    PlanMode,
    PlanningBasis,
    PlanVersionStatus,
    Priority,
    QuestionText,
    QuestionValidity,
    ReasonText,
    Revision,
    Score,
    ShortText,
    TaskKind,
    TaskStatus,
    Timestamp,
    Timezone,
    UnscheduledReason,
    Username,
    ViolationCode,
)
from app.domain.validation import unique_items


class Answer(ApiRequest):
    question_id: Identifier = Field(default=..., alias="questionId")
    option_id: OptionId = Field(default=..., alias="optionId")


class AssessmentCreateRequest(ApiRequest):
    kind: AssessmentKind = Field(default=..., alias="kind")
    knowledge_point_ids: Annotated[
        list[Identifier],
        AfterValidator(unique_items),
        Field(min_length=0, json_schema_extra={"uniqueItems": True}),
    ] = Field(default=[], alias="knowledgePointIds")
    question_count: Annotated[int, Field(ge=1, le=20)] = Field(default=10, alias="questionCount")
    consent_id: Identifier = Field(default=..., alias="consentId")
    idempotency_key: IdempotencyKey = Field(default=..., alias="idempotencyKey")


class AssessmentJobResult(ApiResponse):
    type: Literal["assessment"] = Field(default=..., alias="type")
    assessment_id: Identifier = Field(default=..., alias="assessmentId")


class AssessmentSummary(ApiResponse):
    id: Identifier = Field(default=..., alias="id")
    course_id: Identifier = Field(default=..., alias="courseId")
    kind: AssessmentKind = Field(default=..., alias="kind")
    status: AssessmentStatus = Field(default=..., alias="status")
    question_count: Annotated[int, Field(ge=1, le=20)] = Field(default=..., alias="questionCount")
    created_at: Timestamp = Field(default=..., alias="createdAt")
    submission_id: Identifier | None = Field(default=..., alias="submissionId")


class ConsentCreateRequest(ApiRequest):
    purpose: ConsentPurpose = Field(default=..., alias="purpose")
    course_ids: Annotated[
        list[Identifier],
        AfterValidator(unique_items),
        Field(min_length=0, max_length=10, json_schema_extra={"uniqueItems": True}),
    ] = Field(default=..., alias="courseIds")
    data_categories: Annotated[
        list[DataCategory],
        AfterValidator(unique_items),
        Field(min_length=1, json_schema_extra={"uniqueItems": True}),
    ] = Field(default=..., alias="dataCategories")
    expires_in_seconds: Literal[-1] | Annotated[int, Field(ge=60, le=86400)] = Field(
        default=86400, alias="expiresInSeconds"
    )
    idempotency_key: IdempotencyKey = Field(default=..., alias="idempotencyKey")


class Course(ApiResponse):
    id: Identifier = Field(default=..., alias="id")
    name: ShortText = Field(default=..., alias="name")
    description: DescriptionText = Field(default=..., alias="description")
    exam_at: MinuteTimestamp | None = Field(default=..., alias="examAt")
    priority: Priority = Field(default=..., alias="priority")
    revision: Revision = Field(default=..., alias="revision")
    diagnostic_decision: DiagnosticDecision = Field(default=..., alias="diagnosticDecision")


class CourseCreateRequest(ApiRequest):
    name: ShortText = Field(default=..., alias="name")
    description: DescriptionText = Field(default="", alias="description")
    exam_at: MinuteTimestamp | None = Field(default=..., alias="examAt")
    priority: Priority = Field(default=3, alias="priority")
    idempotency_key: IdempotencyKey = Field(default=..., alias="idempotencyKey")


class CoursePatchRequest(ApiRequest):
    revision: Revision = Field(default=..., alias="revision")
    name: ShortText | MISSING = Field(default=MISSING, alias="name")
    description: DescriptionText | MISSING = Field(default=MISSING, alias="description")
    exam_at: MinuteTimestamp | None | MISSING = Field(default=MISSING, alias="examAt")
    priority: Priority | MISSING = Field(default=MISSING, alias="priority")
    included_knowledge_point_ids: (
        Annotated[
            list[Identifier],
            AfterValidator(unique_items),
            Field(min_length=0, json_schema_extra={"uniqueItems": True}),
        ]
        | MISSING
    ) = Field(default=MISSING, alias="includedKnowledgePointIds")


class CourseProgress(ApiResponse):
    course_id: Identifier = Field(default=..., alias="courseId")
    required_task_count: Annotated[int, Field(ge=0)] = Field(default=..., alias="requiredTaskCount")
    completed_required_task_count: Annotated[int, Field(ge=0)] = Field(
        default=..., alias="completedRequiredTaskCount"
    )
    completion_percent: Score | None = Field(default=..., alias="completionPercent")
    scheduled_minutes: Annotated[int, Field(ge=0)] = Field(default=..., alias="scheduledMinutes")
    remaining_minutes: Annotated[int, Field(ge=0)] = Field(default=..., alias="remainingMinutes")
    completed_task_minutes: Annotated[int, Field(ge=0)] = Field(
        default=..., alias="completedTaskMinutes"
    )
    measured_knowledge_point_count: Annotated[int, Field(ge=0)] = Field(
        default=..., alias="measuredKnowledgePointCount"
    )
    total_knowledge_point_count: Annotated[int, Field(ge=0)] = Field(
        default=..., alias="totalKnowledgePointCount"
    )
    mean_measured_score: Score | None = Field(default=..., alias="meanMeasuredScore")
    self_assessed_knowledge_point_count: Annotated[int, Field(ge=0)] = Field(
        default=..., alias="selfAssessedKnowledgePointCount"
    )
    mean_self_assessment: Score | None = Field(default=..., alias="meanSelfAssessment")
    exam_at: MinuteTimestamp | None = Field(default=..., alias="examAt")


class CourseQuestionRequest(ApiRequest):
    question: QuestionText = Field(default=..., alias="question")
    consent_id: Identifier = Field(default=..., alias="consentId")
    idempotency_key: IdempotencyKey = Field(default=..., alias="idempotencyKey")


class DeleteCounts(ApiResponse):
    materials: Annotated[int, Field(ge=0)] = Field(default=..., alias="materials")
    knowledge_points: Annotated[int, Field(ge=0)] = Field(default=..., alias="knowledgePoints")
    assessments: Annotated[int, Field(ge=0)] = Field(default=..., alias="assessments")
    submissions: Annotated[int, Field(ge=0)] = Field(default=..., alias="submissions")
    affected_tasks: Annotated[int, Field(ge=0)] = Field(default=..., alias="affectedTasks")


class DiagnosticDecisionRequest(ApiRequest):
    revision: Revision = Field(default=..., alias="revision")
    decision: Literal["deferred", "skipped", "undecided"] = Field(default=..., alias="decision")


class DiagnosticDecisionResponse(ApiResponse):
    course_id: Identifier = Field(default=..., alias="courseId")
    diagnostic_decision: DiagnosticDecision = Field(default=..., alias="diagnosticDecision")
    revision: Revision = Field(default=..., alias="revision")


class DraftDecisionRequest(ApiRequest):
    plan_name: ShortText | MISSING = Field(default=MISSING, alias="planName")
    revision: Revision = Field(default=..., alias="revision")
    idempotency_key: IdempotencyKey = Field(default=..., alias="idempotencyKey")


class PlanVersionPatchRequest(ApiRequest):
    name: ShortText = Field(default=..., alias="name")


class PlanVersionActivateRequest(ApiRequest):
    plan_name: ShortText | MISSING = Field(default=MISSING, alias="planName")
    idempotency_key: IdempotencyKey = Field(default=..., alias="idempotencyKey")


class DraftRejectionResponse(ApiResponse):
    draft_id: Identifier = Field(default=..., alias="draftId")
    revision: Revision = Field(default=..., alias="revision")
    status: Literal["rejected"] = Field(default=..., alias="status")
    current_plan_version_id: Identifier | None = Field(default=..., alias="currentPlanVersionId")


class ErrorDetail(ApiResponse):
    code: HttpErrorCode = Field(default=..., alias="code")
    message: ReasonText = Field(default=..., alias="message")
    details: JsonDetails = Field(default=..., alias="details")
    retryable: bool = Field(default=..., alias="retryable")
    request_id: Identifier = Field(default=..., alias="requestId")


class IdempotentRequest(ApiRequest):
    idempotency_key: IdempotencyKey = Field(default=..., alias="idempotencyKey")


class InitialPlanRequest(ApiRequest):
    plan_name: ShortText | MISSING = Field(default=MISSING, alias="planName")
    user_instruction: QuestionText | MISSING = Field(default=MISSING, alias="userInstruction")
    mode: Literal["initial"] = Field(default=..., alias="mode")
    course_ids: Annotated[
        list[Identifier],
        AfterValidator(unique_items),
        Field(min_length=1, max_length=10, json_schema_extra={"uniqueItems": True}),
    ] = Field(default=..., alias="courseIds")
    base_plan_version_id: None = Field(default=..., alias="basePlanVersionId")
    consent_id: Identifier = Field(default=..., alias="consentId")
    idempotency_key: IdempotencyKey = Field(default=..., alias="idempotencyKey")


class JobExecutionError(ApiResponse):
    code: JobErrorCode = Field(default=..., alias="code")
    message: ReasonText = Field(default=..., alias="message")
    details: JsonDetails = Field(default=..., alias="details")
    retryable: bool = Field(default=..., alias="retryable")
    request_id: Identifier = Field(default=..., alias="requestId")


class JobReceipt(ApiResponse):
    job_id: Identifier = Field(default=..., alias="jobId")
    status: Literal["pending"] = Field(default=..., alias="status")
    resource_id: Identifier | None = Field(default=..., alias="resourceId")


class KnowledgeCreateRequest(ApiRequest):
    title: ShortText = Field(default=..., alias="title")
    chapter: ShortText = Field(default="未分类", alias="chapter")
    description: DescriptionText = Field(default="", alias="description")
    included: bool = Field(default=True, alias="included")
    source_chunk_ids: Annotated[
        list[Identifier],
        AfterValidator(unique_items),
        Field(min_length=0, json_schema_extra={"uniqueItems": True}),
    ] = Field(default=[], alias="sourceChunkIds")
    idempotency_key: IdempotencyKey = Field(default=..., alias="idempotencyKey")


class KnowledgePatchRequest(ApiRequest):
    revision: Revision = Field(default=..., alias="revision")
    title: ShortText | MISSING = Field(default=MISSING, alias="title")
    chapter: ShortText | MISSING = Field(default=MISSING, alias="chapter")
    description: DescriptionText | MISSING = Field(default=MISSING, alias="description")
    included: bool | MISSING = Field(default=MISSING, alias="included")
    source_chunk_ids: (
        Annotated[
            list[Identifier],
            AfterValidator(unique_items),
            Field(min_length=0, json_schema_extra={"uniqueItems": True}),
        ]
        | MISSING
    ) = Field(default=MISSING, alias="sourceChunkIds")


class LoginRequest(ApiRequest):
    username: Username = Field(default=..., alias="username")
    password: Password = Field(default=..., alias="password")


class ManualAdjustmentRequest(ApiRequest):
    plan_name: ShortText | MISSING = Field(default=MISSING, alias="planName")
    adjustment_scope: Literal["overdue", "today", "insert"] | MISSING = Field(
        default=MISSING, alias="adjustmentScope"
    )
    minutes_per_point: Annotated[int, Field(ge=5, le=120)] | MISSING = Field(
        default=MISSING, alias="minutesPerPoint"
    )
    mode: Literal["manual_adjustment"] = Field(default=..., alias="mode")
    course_ids: Annotated[
        list[Identifier],
        AfterValidator(unique_items),
        Field(min_length=1, max_length=10, json_schema_extra={"uniqueItems": True}),
    ] = Field(default=..., alias="courseIds")
    base_plan_version_id: Identifier = Field(default=..., alias="basePlanVersionId")
    consent_id: None = Field(default=..., alias="consentId")
    idempotency_key: IdempotencyKey = Field(default=..., alias="idempotencyKey")


class Mastery(ApiResponse):
    knowledge_point_id: Identifier = Field(default=..., alias="knowledgePointId")
    measured_score: Score | None = Field(default=..., alias="measuredScore")
    sample_count: Annotated[int, Field(ge=0)] = Field(default=..., alias="sampleCount")
    measured_at: Timestamp | None = Field(default=..., alias="measuredAt")
    self_assessment: Score | None = Field(default=..., alias="selfAssessment")
    self_assessed_at: Timestamp | None = Field(default=..., alias="selfAssessedAt")
    planning_basis: PlanningBasis = Field(default=..., alias="planningBasis")
    planning_score: Score | None = Field(default=..., alias="planningScore")
    revision: Revision = Field(default=..., alias="revision")


class Material(ApiResponse):
    id: Identifier = Field(default=..., alias="id")
    course_id: Identifier = Field(default=..., alias="courseId")
    file_name: Annotated[str, Field(min_length=1, max_length=2000)] = Field(
        default=..., alias="fileName"
    )
    size_bytes: Annotated[int, Field(ge=0, le=20971520)] = Field(default=..., alias="sizeBytes")
    page_count: Annotated[int, Field(ge=1, le=50)] = Field(default=..., alias="pageCount")
    status: MaterialStatus = Field(default=..., alias="status")
    unparsed_pages: Annotated[
        list[Annotated[int, Field(ge=1, le=50)]],
        AfterValidator(unique_items),
        Field(min_length=0, max_length=50, json_schema_extra={"uniqueItems": True}),
    ] = Field(default=..., alias="unparsedPages")
    revision: Revision = Field(default=..., alias="revision")
    job_id: Identifier = Field(default=..., alias="jobId")
    created_at: Timestamp = Field(default=..., alias="createdAt")


class MaterialJobResult(ApiResponse):
    type: Literal["material"] = Field(default=..., alias="type")
    material_id: Identifier = Field(default=..., alias="materialId")
    unparsed_pages: Annotated[
        list[Annotated[int, Field(ge=1, le=50)]],
        AfterValidator(unique_items),
        Field(min_length=0, max_length=50, json_schema_extra={"uniqueItems": True}),
    ] = Field(default=..., alias="unparsedPages")


class MaterialPage(ApiResponse):
    page: Annotated[int, Field(ge=1, le=50)] = Field(default=..., alias="page")
    text: Annotated[str, Field(min_length=1, max_length=2000)] | None = Field(
        default=..., alias="text"
    )
    parsed: bool = Field(default=..., alias="parsed")


class MaterialUploadRequest(ApiRequest):
    files: Annotated[list[bytes], Field(min_length=1, max_length=5)] = Field(
        default=..., alias="files"
    )
    consent_id: Identifier = Field(default=..., alias="consentId")
    idempotency_key: IdempotencyKey = Field(default=..., alias="idempotencyKey")


class ModelConsent(ApiResponse):
    id: Identifier = Field(default=..., alias="id")
    purpose: ConsentPurpose = Field(default=..., alias="purpose")
    course_ids: Annotated[
        list[Identifier],
        AfterValidator(unique_items),
        Field(min_length=0, max_length=10, json_schema_extra={"uniqueItems": True}),
    ] = Field(default=..., alias="courseIds")
    data_categories: Annotated[
        list[DataCategory],
        AfterValidator(unique_items),
        Field(min_length=1, json_schema_extra={"uniqueItems": True}),
    ] = Field(default=..., alias="dataCategories")
    status: ConsentStatus = Field(default=..., alias="status")
    created_at: Timestamp = Field(default=..., alias="createdAt")
    expires_at: Timestamp = Field(default=..., alias="expiresAt")


class NoteRegion(ApiRequest):
    page: Annotated[int, Field(ge=1, le=50)]
    x: Annotated[float, Field(ge=0, le=1)]
    y: Annotated[float, Field(ge=0, le=1)]
    width: Annotated[float, Field(gt=0, le=1)]
    height: Annotated[float, Field(gt=0, le=1)]


class Note(ApiResponse):
    regions: Annotated[list[NoteRegion], Field(max_length=100)] | MISSING = Field(default=MISSING)
    id: Identifier = Field(default=..., alias="id")
    material_id: Identifier = Field(default=..., alias="materialId")
    page: Annotated[int, Field(ge=1, le=50)] = Field(default=..., alias="page")
    quote: str = Field(default=..., max_length=500, alias="quote")
    text: ReasonText = Field(default=..., alias="text")
    revision: Revision = Field(default=..., alias="revision")
    created_at: Timestamp = Field(default=..., alias="createdAt")


class NoteCreateRequest(ApiRequest):
    regions: Annotated[list[NoteRegion], Field(max_length=100)] | MISSING = Field(default=MISSING)
    page: Annotated[int, Field(ge=1, le=50)] = Field(default=..., alias="page")
    quote: str = Field(default=..., max_length=500, alias="quote")
    text: ReasonText = Field(default=..., alias="text")
    idempotency_key: IdempotencyKey = Field(default=..., alias="idempotencyKey")


class NotePatchRequest(ApiRequest):
    regions: Annotated[list[NoteRegion], Field(max_length=100)] | MISSING = Field(default=MISSING)
    revision: Revision = Field(default=..., alias="revision")
    text: ReasonText | MISSING = Field(default=MISSING, alias="text")


class PasswordChangeRequest(ApiRequest):
    current_password: Password = Field(default=..., alias="currentPassword")
    new_password: Password = Field(default=..., alias="newPassword")
    confirm_password: Password = Field(default=..., alias="confirmPassword")


class PendingJob(ApiResponse):
    job_id: Identifier = Field(default=..., alias="jobId")
    kind: JobKind = Field(default=..., alias="kind")
    status: Literal["pending", "running"] = Field(default=..., alias="status")
    stage: JobStage = Field(default=..., alias="stage")
    attempt: Annotated[int, Field(ge=1, le=3)] = Field(default=..., alias="attempt")
    resource_id: Identifier | None = Field(default=..., alias="resourceId")
    course_ids: Annotated[
        list[Identifier],
        AfterValidator(unique_items),
        Field(min_length=1, max_length=10, json_schema_extra={"uniqueItems": True}),
    ] = Field(default=..., alias="courseIds")
    result: None = Field(default=..., alias="result")
    error: None = Field(default=..., alias="error")
    created_at: Timestamp = Field(default=..., alias="createdAt")
    updated_at: Timestamp = Field(default=..., alias="updatedAt")
    cancel_requested: bool = Field(default=..., alias="cancelRequested")
    can_retry: Literal[False] = Field(default=..., alias="canRetry")


class PlanDraftJobResult(ApiResponse):
    type: Literal["plan_draft"] = Field(default=..., alias="type")
    draft_id: Identifier = Field(default=..., alias="draftId")
    revision: Revision = Field(default=..., alias="revision")


class PlanDraftSummary(ApiResponse):
    name: ShortText | None | MISSING = Field(default=MISSING, alias="name")
    user_instruction: QuestionText | None | MISSING = Field(
        default=MISSING, alias="userInstruction"
    )
    strategy_summary: ReasonText | None | MISSING = Field(default=MISSING, alias="strategySummary")
    thinking_steps: Annotated[list[ShortText], Field(min_length=0, max_length=8)] | MISSING = Field(
        default=MISSING, alias="thinkingSteps"
    )
    draft_id: Identifier = Field(default=..., alias="draftId")
    mode: PlanMode = Field(default=..., alias="mode")
    revision: Revision = Field(default=..., alias="revision")
    input_revision: Revision = Field(default=..., alias="inputRevision")
    base_plan_version_id: Identifier | None = Field(default=..., alias="basePlanVersionId")
    status: PlanDraftStatus = Field(default=..., alias="status")
    feasibility: Feasibility = Field(default=..., alias="feasibility")
    can_confirm: bool = Field(default=..., alias="canConfirm")
    stale: bool = Field(default=..., alias="stale")
    course_ids: Annotated[
        list[Identifier],
        AfterValidator(unique_items),
        Field(min_length=1, max_length=10, json_schema_extra={"uniqueItems": True}),
    ] = Field(default=..., alias="courseIds")
    created_at: Timestamp = Field(default=..., alias="createdAt")


class PlanImpact(ApiResponse):
    review_suggested: bool = Field(default=..., alias="reviewSuggested")
    affected_task_keys: Annotated[
        list[Identifier],
        AfterValidator(unique_items),
        Field(min_length=0, json_schema_extra={"uniqueItems": True}),
    ] = Field(default=..., alias="affectedTaskKeys")
    reasons: Annotated[list[ReasonText], Field(min_length=0)] = Field(default=..., alias="reasons")


class PlanVersionSummary(ApiResponse):
    name: ShortText | None | MISSING = Field(default=MISSING, alias="name")
    user_instruction: QuestionText | None | MISSING = Field(
        default=MISSING, alias="userInstruction"
    )
    strategy_summary: ReasonText | None | MISSING = Field(default=MISSING, alias="strategySummary")
    thinking_steps: Annotated[list[ShortText], Field(min_length=0, max_length=8)] | MISSING = Field(
        default=MISSING, alias="thinkingSteps"
    )
    id: Identifier = Field(default=..., alias="id")
    status: PlanVersionStatus = Field(default=..., alias="status")
    version_number: Annotated[int, Field(ge=1)] = Field(default=..., alias="versionNumber")
    course_ids: Annotated[
        list[Identifier],
        AfterValidator(unique_items),
        Field(min_length=1, max_length=10, json_schema_extra={"uniqueItems": True}),
    ] = Field(default=..., alias="courseIds")
    base_plan_version_id: Identifier | None = Field(default=..., alias="basePlanVersionId")
    confirmed_at: Timestamp = Field(default=..., alias="confirmedAt")


class Preferences(ApiResponse):
    revision: InitialRevision = Field(default=..., alias="revision")
    learning_mode: Literal["focus", "fragment", "sprint"] = Field(default=..., alias="learningMode")
    auto_sprint_days: Annotated[int, Field(ge=0, le=30)] = Field(
        default=..., alias="autoSprintDays"
    )
    preferred_task_minutes: Annotated[int, Field(ge=15, le=120)] = Field(
        default=..., alias="preferredTaskMinutes"
    )
    theme: Literal["light", "dark", "system"] = Field(default=..., alias="theme")
    font_size: Annotated[int, Field(ge=12, le=24)] = Field(default=..., alias="fontSize")


class PreferencesPutRequest(ApiRequest):
    revision: InitialRevision = Field(default=..., alias="revision")
    learning_mode: Literal["focus", "fragment", "sprint"] = Field(default=..., alias="learningMode")
    auto_sprint_days: Annotated[int, Field(ge=0, le=30)] = Field(
        default=..., alias="autoSprintDays"
    )
    preferred_task_minutes: Annotated[int, Field(ge=15, le=120)] = Field(
        default=..., alias="preferredTaskMinutes"
    )
    theme: Literal["light", "dark", "system"] = Field(default=..., alias="theme")
    font_size: Annotated[int, Field(ge=12, le=24)] = Field(default=..., alias="fontSize")


class PublicOption(ApiResponse):
    id: OptionId = Field(default=..., alias="id")
    text: OptionText = Field(default=..., alias="text")


class QuestionFeedbackRequest(ApiRequest):
    reason: ReasonText = Field(default=..., alias="reason")
    idempotency_key: IdempotencyKey = Field(default=..., alias="idempotencyKey")


class QuestionJobResult(ApiResponse):
    type: Literal["course_question"] = Field(default=..., alias="type")
    question_id: Identifier = Field(default=..., alias="questionId")


class RegisterRequest(ApiRequest):
    username: Username = Field(default=..., alias="username")
    password: Password = Field(default=..., alias="password")
    confirm_password: Password = Field(default=..., alias="confirmPassword")
    nickname: Nickname = Field(default=..., alias="nickname")


class ReplanRequest(ApiRequest):
    plan_name: ShortText | MISSING = Field(default=MISSING, alias="planName")
    user_instruction: QuestionText | MISSING = Field(default=MISSING, alias="userInstruction")
    scope_mode: Literal["continue", "fresh"] | MISSING = Field(default=MISSING, alias="scopeMode")
    mode: Literal["replan"] = Field(default=..., alias="mode")
    course_ids: Annotated[
        list[Identifier],
        AfterValidator(unique_items),
        Field(min_length=1, max_length=10, json_schema_extra={"uniqueItems": True}),
    ] = Field(default=..., alias="courseIds")
    base_plan_version_id: Identifier = Field(default=..., alias="basePlanVersionId")
    consent_id: Identifier = Field(default=..., alias="consentId")
    idempotency_key: IdempotencyKey = Field(default=..., alias="idempotencyKey")


class ReprocessRequest(ApiRequest):
    revision: Revision = Field(default=..., alias="revision")
    consent_id: Identifier = Field(default=..., alias="consentId")
    idempotency_key: IdempotencyKey = Field(default=..., alias="idempotencyKey")


class ScheduleConflict(ApiResponse):
    code: ViolationCode = Field(default=..., alias="code")
    task_keys: Annotated[
        list[Identifier],
        AfterValidator(unique_items),
        Field(min_length=0, json_schema_extra={"uniqueItems": True}),
    ] = Field(default=..., alias="taskKeys")
    date: LocalDate | None = Field(default=..., alias="date")
    details: JsonDetails = Field(default=..., alias="details")


class SearchRequest(ApiRequest):
    query: QuestionText = Field(default=..., alias="query")
    limit: Annotated[int, Field(ge=1, le=10)] = Field(default=5, alias="limit")
    offset: Annotated[int, Field(ge=0)] = Field(default=0, alias="offset")


class SelfAssessmentRequest(ApiRequest):
    revision: InitialRevision = Field(default=..., alias="revision")
    score: Score | None = Field(default=..., alias="score")


class SourceRef(ApiResponse):
    chunk_id: Identifier = Field(default=..., alias="chunkId")
    material_id: Identifier = Field(default=..., alias="materialId")
    file_name: Annotated[str, Field(min_length=1, max_length=2000)] = Field(
        default=..., alias="fileName"
    )
    page: Annotated[int, Field(ge=1)] = Field(default=..., alias="page")
    valid: bool = Field(default=..., alias="valid")


class TaskEdit(ApiRequest):
    task_key: Identifier = Field(default=..., alias="taskKey")
    estimated_minutes: Minutes | MISSING = Field(default=MISSING, alias="estimatedMinutes")
    priority: Priority | MISSING = Field(default=MISSING, alias="priority")
    fixed_start_at: MinuteTimestamp | None | MISSING = Field(default=MISSING, alias="fixedStartAt")


class TaskProgressRequest(ApiRequest):
    plan_version_id: Identifier = Field(default=..., alias="planVersionId")
    progress_revision: Revision = Field(default=..., alias="progressRevision")
    status: TaskStatus = Field(default=..., alias="status")
    remaining_minutes: Annotated[int, Field(ge=0, le=1440)] = Field(
        default=..., alias="remainingMinutes"
    )
    idempotency_key: IdempotencyKey = Field(default=..., alias="idempotencyKey")


class TaskTiming(ApiResponse):
    start_at: MinuteTimestamp = Field(default=..., alias="startAt")
    end_at: MinuteTimestamp = Field(default=..., alias="endAt")
    estimated_minutes: Minutes = Field(default=..., alias="estimatedMinutes")


class TimeSlot(ApiRequest):
    start: Annotated[str, Field(pattern="^(?:[01][0-9]|2[0-3]):[0-5][0-9]$")] = Field(
        default=..., alias="start"
    )
    end: Annotated[str, Field(pattern="^(?:(?:[01][0-9]|2[0-3]):[0-5][0-9]|24:00)$")] = Field(
        default=..., alias="end"
    )


class UnscheduledStudyTask(ApiResponse):
    task_key: Identifier = Field(default=..., alias="taskKey")
    course_id: Identifier = Field(default=..., alias="courseId")
    knowledge_point_ids: Annotated[
        list[Identifier],
        AfterValidator(unique_items),
        Field(min_length=1, max_length=20, json_schema_extra={"uniqueItems": True}),
    ] = Field(default=..., alias="knowledgePointIds")
    title: ShortText = Field(default=..., alias="title")
    required: bool = Field(default=..., alias="required")
    estimated_minutes: Minutes = Field(default=..., alias="estimatedMinutes")
    reason_code: UnscheduledReason = Field(default=..., alias="reasonCode")
    reason: ReasonText = Field(default=..., alias="reason")


class User(ApiResponse):
    id: Identifier = Field(default=..., alias="id")
    username: Username = Field(default=..., alias="username")
    nickname: Nickname = Field(default=..., alias="nickname")
    revision: Revision = Field(default=..., alias="revision")


class UserPatchRequest(ApiRequest):
    revision: Revision = Field(default=..., alias="revision")
    nickname: Nickname | MISSING = Field(default=MISSING, alias="nickname")


class WeeklySlot(ApiRequest):
    weekday: Annotated[int, Field(ge=1, le=7)] = Field(default=..., alias="weekday")
    start: Annotated[str, Field(pattern="^(?:[01][0-9]|2[0-3]):[0-5][0-9]$")] = Field(
        default=..., alias="start"
    )
    end: Annotated[str, Field(pattern="^(?:(?:[01][0-9]|2[0-3]):[0-5][0-9]|24:00)$")] = Field(
        default=..., alias="end"
    )


class AssessmentGenerationSucceededJob(ApiResponse):
    job_id: Identifier = Field(default=..., alias="jobId")
    kind: Literal["assessment_generation"] = Field(default=..., alias="kind")
    status: Literal["succeeded"] = Field(default=..., alias="status")
    stage: JobStage = Field(default=..., alias="stage")
    attempt: Annotated[int, Field(ge=1, le=3)] = Field(default=..., alias="attempt")
    resource_id: Identifier | None = Field(default=..., alias="resourceId")
    course_ids: Annotated[
        list[Identifier],
        AfterValidator(unique_items),
        Field(min_length=1, max_length=10, json_schema_extra={"uniqueItems": True}),
    ] = Field(default=..., alias="courseIds")
    result: AssessmentJobResult = Field(default=..., alias="result")
    error: None = Field(default=..., alias="error")
    created_at: Timestamp = Field(default=..., alias="createdAt")
    updated_at: Timestamp = Field(default=..., alias="updatedAt")
    cancel_requested: bool = Field(default=..., alias="cancelRequested")
    can_retry: Literal[False] = Field(default=..., alias="canRetry")


class AssessmentList(ApiResponse):
    items: Annotated[list[AssessmentSummary], Field(min_length=0)] = Field(
        default=..., alias="items"
    )
    total: Annotated[int, Field(ge=0)] = Field(default=..., alias="total")


class CancelledJob(ApiResponse):
    job_id: Identifier = Field(default=..., alias="jobId")
    kind: JobKind = Field(default=..., alias="kind")
    status: Literal["cancelled"] = Field(default=..., alias="status")
    stage: JobStage = Field(default=..., alias="stage")
    attempt: Annotated[int, Field(ge=1, le=3)] = Field(default=..., alias="attempt")
    resource_id: Identifier | None = Field(default=..., alias="resourceId")
    course_ids: Annotated[
        list[Identifier],
        AfterValidator(unique_items),
        Field(min_length=1, max_length=10, json_schema_extra={"uniqueItems": True}),
    ] = Field(default=..., alias="courseIds")
    result: None = Field(default=..., alias="result")
    error: JobExecutionError = Field(default=..., alias="error")
    created_at: Timestamp = Field(default=..., alias="createdAt")
    updated_at: Timestamp = Field(default=..., alias="updatedAt")
    cancel_requested: bool = Field(default=..., alias="cancelRequested")
    can_retry: Literal[False] = Field(default=..., alias="canRetry")


class ConsentList(ApiResponse):
    items: Annotated[list[ModelConsent], Field(min_length=0)] = Field(default=..., alias="items")
    total: Annotated[int, Field(ge=0)] = Field(default=..., alias="total")


class CourseEvidenceAnswer(ApiResponse):
    type: Literal["course_evidence"] = Field(default=..., alias="type")
    text: ReasonText = Field(default=..., alias="text")
    sources: Annotated[list[SourceRef], Field(min_length=1, max_length=5)] = Field(
        default=..., alias="sources"
    )
    highlights: Annotated[list[ReasonText], Field(min_length=0, max_length=5)] | MISSING = Field(
        default=MISSING, alias="highlights"
    )


class CourseList(ApiResponse):
    items: Annotated[list[Course], Field(min_length=0)] = Field(default=..., alias="items")
    total: Annotated[int, Field(ge=0)] = Field(default=..., alias="total")


class CourseMutationResponse(ApiResponse):
    course: Course = Field(default=..., alias="course")
    input_revision: Revision = Field(default=..., alias="inputRevision")
    plan_impact: PlanImpact = Field(default=..., alias="planImpact")


class CourseQuestionSucceededJob(ApiResponse):
    job_id: Identifier = Field(default=..., alias="jobId")
    kind: Literal["course_question"] = Field(default=..., alias="kind")
    status: Literal["succeeded"] = Field(default=..., alias="status")
    stage: JobStage = Field(default=..., alias="stage")
    attempt: Annotated[int, Field(ge=1, le=3)] = Field(default=..., alias="attempt")
    resource_id: Identifier | None = Field(default=..., alias="resourceId")
    course_ids: Annotated[
        list[Identifier],
        AfterValidator(unique_items),
        Field(min_length=1, max_length=10, json_schema_extra={"uniqueItems": True}),
    ] = Field(default=..., alias="courseIds")
    result: QuestionJobResult = Field(default=..., alias="result")
    error: None = Field(default=..., alias="error")
    created_at: Timestamp = Field(default=..., alias="createdAt")
    updated_at: Timestamp = Field(default=..., alias="updatedAt")
    cancel_requested: bool = Field(default=..., alias="cancelRequested")
    can_retry: Literal[False] = Field(default=..., alias="canRetry")


class CurrentUserResponse(ApiResponse):
    user: User = Field(default=..., alias="user")
    csrf_token: Annotated[str, Field(min_length=1, max_length=2000)] = Field(
        default=..., alias="csrfToken"
    )


class DateOverride(ApiRequest):
    date: LocalDate = Field(default=..., alias="date")
    slots: Annotated[list[TimeSlot], Field(min_length=0, max_length=12)] = Field(
        default=..., alias="slots"
    )
    daily_limit_minutes: DailyMinutes | None | MISSING = Field(
        default=MISSING, alias="dailyLimitMinutes"
    )


class DeletePreview(ApiResponse):
    resource_type: Literal["course", "material", "submission"] = Field(
        default=..., alias="resourceType"
    )
    resource_id: Identifier = Field(default=..., alias="resourceId")
    delete_token: Annotated[str, Field(min_length=1, max_length=2000)] = Field(
        default=..., alias="deleteToken"
    )
    expires_at: Timestamp = Field(default=..., alias="expiresAt")
    counts: DeleteCounts = Field(default=..., alias="counts")
    affected_task_keys: Annotated[
        list[Identifier],
        AfterValidator(unique_items),
        Field(min_length=0, json_schema_extra={"uniqueItems": True}),
    ] = Field(default=..., alias="affectedTaskKeys")
    warnings: Annotated[list[ReasonText], Field(min_length=0)] = Field(
        default=..., alias="warnings"
    )


class DeleteResponse(ApiResponse):
    resource_type: Literal["course", "material", "submission"] = Field(
        default=..., alias="resourceType"
    )
    resource_id: Identifier = Field(default=..., alias="resourceId")
    deleted: Literal[True] = Field(default=..., alias="deleted")
    counts: DeleteCounts = Field(default=..., alias="counts")
    input_revision: Revision = Field(default=..., alias="inputRevision")
    plan_impact: PlanImpact = Field(default=..., alias="planImpact")


class ErrorResponse(ApiResponse):
    error: ErrorDetail = Field(default=..., alias="error")


class FailedJob(ApiResponse):
    job_id: Identifier = Field(default=..., alias="jobId")
    kind: JobKind = Field(default=..., alias="kind")
    status: Literal["failed"] = Field(default=..., alias="status")
    stage: JobStage = Field(default=..., alias="stage")
    attempt: Annotated[int, Field(ge=1, le=3)] = Field(default=..., alias="attempt")
    resource_id: Identifier | None = Field(default=..., alias="resourceId")
    course_ids: Annotated[
        list[Identifier],
        AfterValidator(unique_items),
        Field(min_length=1, max_length=10, json_schema_extra={"uniqueItems": True}),
    ] = Field(default=..., alias="courseIds")
    result: None = Field(default=..., alias="result")
    error: JobExecutionError = Field(default=..., alias="error")
    created_at: Timestamp = Field(default=..., alias="createdAt")
    updated_at: Timestamp = Field(default=..., alias="updatedAt")
    cancel_requested: bool = Field(default=..., alias="cancelRequested")
    can_retry: bool = Field(default=..., alias="canRetry")


class GeneralExplanationAnswer(ApiResponse):
    type: Literal["general_explanation"] = Field(default=..., alias="type")
    text: ReasonText = Field(default=..., alias="text")
    sources: Annotated[list[SourceRef], Field(min_length=0, max_length=0)] = Field(
        default=..., alias="sources"
    )
    highlights: Annotated[list[ReasonText], Field(min_length=0, max_length=5)] | MISSING = Field(
        default=MISSING, alias="highlights"
    )


type JobResult = Annotated[
    MaterialJobResult | AssessmentJobResult | PlanDraftJobResult | QuestionJobResult,
    Field(discriminator="type"),
]


class KnowledgePoint(ApiResponse):
    id: Identifier = Field(default=..., alias="id")
    course_id: Identifier = Field(default=..., alias="courseId")
    title: ShortText = Field(default=..., alias="title")
    chapter: ShortText = Field(default=..., alias="chapter")
    description: DescriptionText = Field(default=..., alias="description")
    included: bool = Field(default=..., alias="included")
    origin: KnowledgeOrigin = Field(default=..., alias="origin")
    sources: Annotated[list[SourceRef], Field(min_length=0)] = Field(default=..., alias="sources")
    eligible_for_assessment: bool = Field(default=..., alias="eligibleForAssessment")
    revision: Revision = Field(default=..., alias="revision")


class LoginResponse(ApiResponse):
    user: User = Field(default=..., alias="user")
    csrf_token: Annotated[str, Field(min_length=1, max_length=2000)] = Field(
        default=..., alias="csrfToken"
    )
    idle_timeout_seconds: Literal[1800] = Field(default=..., alias="idleTimeoutSeconds")
    absolute_timeout_seconds: Literal[86400] = Field(default=..., alias="absoluteTimeoutSeconds")


class MasteryList(ApiResponse):
    items: Annotated[list[Mastery], Field(min_length=0)] = Field(default=..., alias="items")
    total: Annotated[int, Field(ge=0)] = Field(default=..., alias="total")


class MasteryMutationResponse(ApiResponse):
    mastery: Mastery = Field(default=..., alias="mastery")
    input_revision: Revision = Field(default=..., alias="inputRevision")
    plan_impact: PlanImpact = Field(default=..., alias="planImpact")


class MaterialList(ApiResponse):
    items: Annotated[list[Material], Field(min_length=0)] = Field(default=..., alias="items")
    total: Annotated[int, Field(ge=0)] = Field(default=..., alias="total")


class MaterialPagesResponse(ApiResponse):
    material_id: Identifier = Field(default=..., alias="materialId")
    pages: Annotated[list[MaterialPage], Field(min_length=1, max_length=10)] = Field(
        default=..., alias="pages"
    )
    total_pages: Annotated[int, Field(ge=1, le=50)] = Field(default=..., alias="totalPages")


class MaterialProcessingSucceededJob(ApiResponse):
    job_id: Identifier = Field(default=..., alias="jobId")
    kind: Literal["material_processing"] = Field(default=..., alias="kind")
    status: Literal["succeeded"] = Field(default=..., alias="status")
    stage: JobStage = Field(default=..., alias="stage")
    attempt: Annotated[int, Field(ge=1, le=3)] = Field(default=..., alias="attempt")
    resource_id: Identifier | None = Field(default=..., alias="resourceId")
    course_ids: Annotated[
        list[Identifier],
        AfterValidator(unique_items),
        Field(min_length=1, max_length=10, json_schema_extra={"uniqueItems": True}),
    ] = Field(default=..., alias="courseIds")
    result: MaterialJobResult = Field(default=..., alias="result")
    error: None = Field(default=..., alias="error")
    created_at: Timestamp = Field(default=..., alias="createdAt")
    updated_at: Timestamp = Field(default=..., alias="updatedAt")
    cancel_requested: bool = Field(default=..., alias="cancelRequested")
    can_retry: Literal[False] = Field(default=..., alias="canRetry")


class NoteList(ApiResponse):
    items: Annotated[list[Note], Field(min_length=0)] = Field(default=..., alias="items")
    total: Annotated[int, Field(ge=0)] = Field(default=..., alias="total")


type PlanCreateRequest = Annotated[
    InitialPlanRequest | ReplanRequest | ManualAdjustmentRequest, Field(discriminator="mode")
]


class PlanDraftList(ApiResponse):
    items: Annotated[list[PlanDraftSummary], Field(min_length=0)] = Field(
        default=..., alias="items"
    )
    total: Annotated[int, Field(ge=0)] = Field(default=..., alias="total")


class PlanDraftPatchRequest(ApiRequest):
    revision: Revision = Field(default=..., alias="revision")
    task_edits: Annotated[list[TaskEdit], Field(min_length=1, max_length=200)] = Field(
        default=..., alias="taskEdits"
    )
    idempotency_key: IdempotencyKey = Field(default=..., alias="idempotencyKey")


class PlanGenerationSucceededJob(ApiResponse):
    job_id: Identifier = Field(default=..., alias="jobId")
    kind: Literal["plan_generation"] = Field(default=..., alias="kind")
    status: Literal["succeeded"] = Field(default=..., alias="status")
    stage: JobStage = Field(default=..., alias="stage")
    attempt: Annotated[int, Field(ge=1, le=3)] = Field(default=..., alias="attempt")
    resource_id: Identifier | None = Field(default=..., alias="resourceId")
    course_ids: Annotated[
        list[Identifier],
        AfterValidator(unique_items),
        Field(min_length=1, max_length=10, json_schema_extra={"uniqueItems": True}),
    ] = Field(default=..., alias="courseIds")
    result: PlanDraftJobResult = Field(default=..., alias="result")
    error: None = Field(default=..., alias="error")
    created_at: Timestamp = Field(default=..., alias="createdAt")
    updated_at: Timestamp = Field(default=..., alias="updatedAt")
    cancel_requested: bool = Field(default=..., alias="cancelRequested")
    can_retry: Literal[False] = Field(default=..., alias="canRetry")


class PlanVersionList(ApiResponse):
    items: Annotated[list[PlanVersionSummary], Field(min_length=0)] = Field(
        default=..., alias="items"
    )
    total: Annotated[int, Field(ge=0)] = Field(default=..., alias="total")


class PlanChatRouteRequest(ApiRequest):
    course_ids: Annotated[
        list[Identifier],
        AfterValidator(unique_items),
        Field(min_length=1, max_length=10, json_schema_extra={"uniqueItems": True}),
    ] = Field(default=..., alias="courseIds")
    message: QuestionText = Field(default=..., alias="message")
    has_active_plan: bool = Field(default=..., alias="hasActivePlan")


class PlanChatRouteResponse(ApiResponse):
    intent: Literal["plan", "plan_inspect", "course_question", "chitchat"] = Field(
        default=..., alias="intent"
    )
    confidence: Literal["high", "medium", "low"] = Field(default=..., alias="confidence")
    reason: ShortText = Field(default=..., alias="reason")
    target_course_id: Identifier | None = Field(default=..., alias="targetCourseId")
    reply: ReasonText | None = Field(default=..., alias="reply")
    suggested_action: Literal["none", "generate_plan", "open_materials", "open_availability"] = (
        Field(default=..., alias="suggestedAction")
    )
    routed_by: Literal["llm", "fallback"] = Field(default=..., alias="routedBy")


class PlanChatStageItem(ApiRequest):
    stage: Annotated[str, Field(min_length=1, max_length=64)] = Field(default=..., alias="stage")
    title: Annotated[str, Field(min_length=1, max_length=200)] = Field(default=..., alias="title")
    detail: Annotated[str, Field(max_length=500)] = Field(default=..., alias="detail")
    done: bool = Field(default=..., alias="done")


class PlanChatSourceItem(ApiRequest):
    material_id: Identifier = Field(default=..., alias="materialId")
    file_name: Annotated[str, Field(min_length=1, max_length=255)] = Field(
        default=..., alias="fileName"
    )
    page: Annotated[int, Field(ge=1, le=500)] = Field(default=..., alias="page")


class PlanChatMessageCreateRequest(ApiRequest):
    plan_version_id: Identifier | None | MISSING = Field(default=MISSING, alias="planVersionId")
    client_turn_id: Annotated[str, Field(min_length=1, max_length=80)] = Field(
        default=..., alias="clientTurnId"
    )
    role: Literal["user", "assistant"] = Field(default=..., alias="role")
    content: Annotated[str, Field(max_length=8000)] = Field(default=..., alias="content")
    status: Literal["done", "error"] | MISSING = Field(default=MISSING, alias="status")
    plan_name: Annotated[str, Field(max_length=120)] | None | MISSING = Field(
        default=MISSING, alias="planName"
    )
    course_names: (
        Annotated[list[Annotated[str, Field(min_length=1, max_length=120)]], Field(max_length=20)]
        | MISSING
    ) = Field(default=MISSING, alias="courseNames")
    scope_mode: Literal["continue", "fresh"] | None | MISSING = Field(
        default=MISSING, alias="scopeMode"
    )
    intent: Literal["plan", "plan_inspect", "course_question", "chitchat"] | None | MISSING = Field(
        default=MISSING, alias="intent"
    )
    routed_by: Literal["llm", "fallback"] | None | MISSING = Field(
        default=MISSING, alias="routedBy"
    )
    original_prompt: Annotated[str, Field(max_length=2000)] | None | MISSING = Field(
        default=MISSING, alias="originalPrompt"
    )
    suggested_action: (
        Literal["none", "generate_plan", "open_materials", "open_availability"] | None | MISSING
    ) = Field(default=MISSING, alias="suggestedAction")
    sources: Annotated[list[PlanChatSourceItem], Field(max_length=20)] | MISSING = Field(
        default=MISSING, alias="sources"
    )
    needs_qa_consent_course_id: Identifier | None | MISSING = Field(
        default=MISSING, alias="needsQaConsentCourseId"
    )
    can_retry_fresh: bool | MISSING = Field(default=MISSING, alias="canRetryFresh")
    elapsed_seconds: Annotated[float, Field(ge=0, le=3600)] | None | MISSING = Field(
        default=MISSING, alias="elapsedSeconds"
    )
    stage_history: Annotated[list[PlanChatStageItem], Field(max_length=20)] | MISSING = Field(
        default=MISSING, alias="stageHistory"
    )
    thinking_steps: (
        Annotated[list[Annotated[str, Field(min_length=1, max_length=500)]], Field(max_length=12)]
        | MISSING
    ) = Field(default=MISSING, alias="thinkingSteps")
    draft_id: Identifier | None | MISSING = Field(default=MISSING, alias="draftId")
    error_message: Annotated[str, Field(max_length=1000)] | None | MISSING = Field(
        default=MISSING, alias="errorMessage"
    )


class PlanChatMessage(ApiResponse):
    id: Identifier = Field(default=..., alias="id")
    client_turn_id: Annotated[str, Field(min_length=1, max_length=80)] = Field(
        default=..., alias="clientTurnId"
    )
    plan_version_id: Identifier | None = Field(default=..., alias="planVersionId")
    role: Literal["user", "assistant"] = Field(default=..., alias="role")
    content: Annotated[str, Field(max_length=8000)] = Field(default=..., alias="content")
    created_at: Timestamp = Field(default=..., alias="createdAt")
    status: Literal["done", "error"] | MISSING = Field(default=MISSING, alias="status")
    plan_name: Annotated[str, Field(max_length=120)] | None | MISSING = Field(
        default=MISSING, alias="planName"
    )
    course_names: (
        Annotated[list[Annotated[str, Field(min_length=1, max_length=120)]], Field(max_length=20)]
        | MISSING
    ) = Field(default=MISSING, alias="courseNames")
    scope_mode: Literal["continue", "fresh"] | None | MISSING = Field(
        default=MISSING, alias="scopeMode"
    )
    intent: Literal["plan", "plan_inspect", "course_question", "chitchat"] | None | MISSING = Field(
        default=MISSING, alias="intent"
    )
    routed_by: Literal["llm", "fallback"] | None | MISSING = Field(
        default=MISSING, alias="routedBy"
    )
    original_prompt: Annotated[str, Field(max_length=2000)] | None | MISSING = Field(
        default=MISSING, alias="originalPrompt"
    )
    suggested_action: (
        Literal["none", "generate_plan", "open_materials", "open_availability"] | None | MISSING
    ) = Field(default=MISSING, alias="suggestedAction")
    sources: Annotated[list[PlanChatSourceItem], Field(max_length=20)] | MISSING = Field(
        default=MISSING, alias="sources"
    )
    needs_qa_consent_course_id: Identifier | None | MISSING = Field(
        default=MISSING, alias="needsQaConsentCourseId"
    )
    can_retry_fresh: bool | MISSING = Field(default=MISSING, alias="canRetryFresh")
    elapsed_seconds: Annotated[float, Field(ge=0, le=3600)] | None | MISSING = Field(
        default=MISSING, alias="elapsedSeconds"
    )
    stage_history: Annotated[list[PlanChatStageItem], Field(max_length=20)] | MISSING = Field(
        default=MISSING, alias="stageHistory"
    )
    thinking_steps: (
        Annotated[list[Annotated[str, Field(min_length=1, max_length=500)]], Field(max_length=12)]
        | MISSING
    ) = Field(default=MISSING, alias="thinkingSteps")
    draft_id: Identifier | None | MISSING = Field(default=MISSING, alias="draftId")
    error_message: Annotated[str, Field(max_length=1000)] | None | MISSING = Field(
        default=MISSING, alias="errorMessage"
    )


class PlanChatHistoryResponse(ApiResponse):
    plan_version_id: Identifier | None = Field(default=..., alias="planVersionId")
    items: Annotated[list[PlanChatMessage], Field(min_length=0)] = Field(default=..., alias="items")
    total: Annotated[int, Field(ge=0)] = Field(default=..., alias="total")


class ProgressResponse(ApiResponse):
    items: Annotated[list[CourseProgress], Field(min_length=0)] = Field(default=..., alias="items")
    total: Annotated[int, Field(ge=0)] = Field(default=..., alias="total")


class PublicQuestion(ApiResponse):
    id: Identifier = Field(default=..., alias="id")
    knowledge_point_id: Identifier = Field(default=..., alias="knowledgePointId")
    stem: QuestionText = Field(default=..., alias="stem")
    options: Annotated[list[PublicOption], Field(min_length=4, max_length=4)] = Field(
        default=..., alias="options"
    )


class QuestionResult(ApiResponse):
    question_id: Identifier = Field(default=..., alias="questionId")
    knowledge_point_id: Identifier = Field(default=..., alias="knowledgePointId")
    selected_option_id: OptionId = Field(default=..., alias="selectedOptionId")
    correct_option_id: OptionId = Field(default=..., alias="correctOptionId")
    is_correct: bool | None = Field(default=..., alias="isCorrect")
    validity: QuestionValidity = Field(default=..., alias="validity")
    explanation: ReasonText = Field(default=..., alias="explanation")
    sources: Annotated[list[SourceRef], Field(min_length=0)] = Field(default=..., alias="sources")


class ReplanSucceededJob(ApiResponse):
    job_id: Identifier = Field(default=..., alias="jobId")
    kind: Literal["replan"] = Field(default=..., alias="kind")
    status: Literal["succeeded"] = Field(default=..., alias="status")
    stage: JobStage = Field(default=..., alias="stage")
    attempt: Annotated[int, Field(ge=1, le=3)] = Field(default=..., alias="attempt")
    resource_id: Identifier | None = Field(default=..., alias="resourceId")
    course_ids: Annotated[
        list[Identifier],
        AfterValidator(unique_items),
        Field(min_length=1, max_length=10, json_schema_extra={"uniqueItems": True}),
    ] = Field(default=..., alias="courseIds")
    result: PlanDraftJobResult = Field(default=..., alias="result")
    error: None = Field(default=..., alias="error")
    created_at: Timestamp = Field(default=..., alias="createdAt")
    updated_at: Timestamp = Field(default=..., alias="updatedAt")
    cancel_requested: bool = Field(default=..., alias="cancelRequested")
    can_retry: Literal[False] = Field(default=..., alias="canRetry")


class SearchHit(ApiResponse):
    chunk_id: Identifier = Field(default=..., alias="chunkId")
    text: Annotated[str, Field(min_length=1, max_length=2000)] = Field(default=..., alias="text")
    score: Annotated[float, Field(ge=0, le=1)] = Field(default=..., alias="score")
    source: SourceRef = Field(default=..., alias="source")


class CompletionUndo(ApiResponse):
    status: Literal["not_started", "in_progress"] = Field(default=..., alias="status")
    remaining_minutes: Minutes = Field(default=..., alias="remainingMinutes")


class StudyTask(ApiResponse):
    task_key: Identifier = Field(default=..., alias="taskKey")
    course_id: Identifier = Field(default=..., alias="courseId")
    knowledge_point_ids: Annotated[
        list[Identifier],
        AfterValidator(unique_items),
        Field(min_length=1, max_length=20, json_schema_extra={"uniqueItems": True}),
    ] = Field(default=..., alias="knowledgePointIds")
    title: ShortText = Field(default=..., alias="title")
    kind: TaskKind = Field(default=..., alias="kind")
    required: bool = Field(default=..., alias="required")
    estimated_minutes: Minutes = Field(default=..., alias="estimatedMinutes")
    priority: Priority = Field(default=..., alias="priority")
    reason: ReasonText = Field(default=..., alias="reason")
    dependency_task_keys: Annotated[
        list[Identifier],
        AfterValidator(unique_items),
        Field(min_length=0, json_schema_extra={"uniqueItems": True}),
    ] = Field(default=..., alias="dependencyTaskKeys")
    source_refs: Annotated[list[SourceRef], Field(min_length=0)] = Field(
        default=..., alias="sourceRefs"
    )
    start_at: MinuteTimestamp = Field(default=..., alias="startAt")
    end_at: MinuteTimestamp = Field(default=..., alias="endAt")
    status: TaskStatus = Field(default=..., alias="status")
    remaining_minutes: Annotated[int, Field(ge=0, le=1440)] = Field(
        default=..., alias="remainingMinutes"
    )
    progress_revision: Revision = Field(default=..., alias="progressRevision")
    overdue: bool = Field(default=..., alias="overdue")
    undo_completion: CompletionUndo | MISSING = Field(default=MISSING, alias="undoCompletion")
    execution_state: ExecutionState = Field(default=..., alias="executionState")
    execution_reasons: Annotated[list[ReasonText], Field(min_length=0)] = Field(
        default=..., alias="executionReasons"
    )
    fixed_start_at: MinuteTimestamp | None = Field(default=..., alias="fixedStartAt")


class SubmissionRequest(ApiRequest):
    answers: Annotated[list[Answer], Field(min_length=1, max_length=20)] = Field(
        default=..., alias="answers"
    )
    idempotency_key: IdempotencyKey = Field(default=..., alias="idempotencyKey")


class TaskDiff(ApiResponse):
    task_key: Identifier = Field(default=..., alias="taskKey")
    change: Literal["added", "removed", "rescheduled", "updated", "unchanged", "unscheduled"] = (
        Field(default=..., alias="change")
    )
    before: TaskTiming | None = Field(default=..., alias="before")
    after: TaskTiming | None = Field(default=..., alias="after")
    reason: ReasonText = Field(default=..., alias="reason")


class UploadReceipt(ApiResponse):
    jobs: Annotated[list[JobReceipt], Field(min_length=1, max_length=5)] = Field(
        default=..., alias="jobs"
    )


type AnswerPart = Annotated[
    CourseEvidenceAnswer | GeneralExplanationAnswer, Field(discriminator="type")
]


class Assessment(ApiResponse):
    id: Identifier = Field(default=..., alias="id")
    course_id: Identifier = Field(default=..., alias="courseId")
    kind: AssessmentKind = Field(default=..., alias="kind")
    status: AssessmentStatus = Field(default=..., alias="status")
    question_count: Annotated[int, Field(ge=1, le=20)] = Field(default=..., alias="questionCount")
    created_at: Timestamp = Field(default=..., alias="createdAt")
    submission_id: Identifier | None = Field(default=..., alias="submissionId")
    questions: Annotated[list[PublicQuestion], Field(min_length=1, max_length=20)] = Field(
        default=..., alias="questions"
    )


class AssessmentResult(ApiResponse):
    assessment_id: Identifier = Field(default=..., alias="assessmentId")
    submission_id: Identifier = Field(default=..., alias="submissionId")
    score: Score | None = Field(default=..., alias="score")
    valid_question_count: Annotated[int, Field(ge=0, le=20)] = Field(
        default=..., alias="validQuestionCount"
    )
    correct_count: Annotated[int, Field(ge=0, le=20)] = Field(default=..., alias="correctCount")
    submitted_at: Timestamp = Field(default=..., alias="submittedAt")
    mastery_updates: Annotated[list[Mastery], Field(min_length=0)] = Field(
        default=..., alias="masteryUpdates"
    )
    plan_impact: PlanImpact = Field(default=..., alias="planImpact")
    question_results: Annotated[list[QuestionResult], Field(min_length=1, max_length=20)] = Field(
        default=..., alias="questionResults"
    )


class Availability(ApiResponse):
    revision: InitialRevision = Field(default=..., alias="revision")
    timezone: Timezone = Field(default=..., alias="timezone")
    planning_start_at: MinuteTimestamp | None = Field(default=..., alias="planningStartAt")
    daily_limit_minutes: DailyMinutes = Field(default=..., alias="dailyLimitMinutes")
    weekly_slots: Annotated[list[WeeklySlot], Field(min_length=0, max_length=84)] = Field(
        default=..., alias="weeklySlots"
    )
    date_overrides: Annotated[list[DateOverride], Field(min_length=0, max_length=90)] = Field(
        default=..., alias="dateOverrides"
    )


class AvailabilityPutRequest(ApiRequest):
    revision: InitialRevision = Field(default=..., alias="revision")
    timezone: Timezone = Field(default=..., alias="timezone")
    planning_start_at: MinuteTimestamp = Field(default=..., alias="planningStartAt")
    daily_limit_minutes: DailyMinutes = Field(default=..., alias="dailyLimitMinutes")
    weekly_slots: Annotated[list[WeeklySlot], Field(min_length=0, max_length=84)] = Field(
        default=..., alias="weeklySlots"
    )
    date_overrides: Annotated[list[DateOverride], Field(min_length=0, max_length=90)] = Field(
        default=..., alias="dateOverrides"
    )


type Job = (
    PendingJob
    | FailedJob
    | CancelledJob
    | MaterialProcessingSucceededJob
    | AssessmentGenerationSucceededJob
    | PlanGenerationSucceededJob
    | ReplanSucceededJob
    | CourseQuestionSucceededJob
)


class KnowledgeMutationResponse(ApiResponse):
    knowledge_point: KnowledgePoint = Field(default=..., alias="knowledgePoint")
    input_revision: Revision = Field(default=..., alias="inputRevision")
    plan_impact: PlanImpact = Field(default=..., alias="planImpact")


class KnowledgePointList(ApiResponse):
    items: Annotated[list[KnowledgePoint], Field(min_length=0)] = Field(default=..., alias="items")
    total: Annotated[int, Field(ge=0)] = Field(default=..., alias="total")


class PlanDraft(ApiResponse):
    name: ShortText | None | MISSING = Field(default=MISSING, alias="name")
    user_instruction: QuestionText | None | MISSING = Field(
        default=MISSING, alias="userInstruction"
    )
    strategy_summary: ReasonText | None | MISSING = Field(default=MISSING, alias="strategySummary")
    thinking_steps: Annotated[list[ShortText], Field(min_length=0, max_length=8)] | MISSING = Field(
        default=MISSING, alias="thinkingSteps"
    )
    draft_id: Identifier = Field(default=..., alias="draftId")
    mode: PlanMode = Field(default=..., alias="mode")
    revision: Revision = Field(default=..., alias="revision")
    input_revision: Revision = Field(default=..., alias="inputRevision")
    base_plan_version_id: Identifier | None = Field(default=..., alias="basePlanVersionId")
    status: PlanDraftStatus = Field(default=..., alias="status")
    feasibility: Feasibility = Field(default=..., alias="feasibility")
    can_confirm: bool = Field(default=..., alias="canConfirm")
    stale: bool = Field(default=..., alias="stale")
    course_ids: Annotated[
        list[Identifier],
        AfterValidator(unique_items),
        Field(min_length=1, max_length=10, json_schema_extra={"uniqueItems": True}),
    ] = Field(default=..., alias="courseIds")
    created_at: Timestamp = Field(default=..., alias="createdAt")
    tasks: Annotated[list[StudyTask], Field(min_length=0, max_length=200)] = Field(
        default=..., alias="tasks"
    )
    unscheduled_tasks: Annotated[
        list[UnscheduledStudyTask], Field(min_length=0, max_length=200)
    ] = Field(default=..., alias="unscheduledTasks")
    conflicts: Annotated[list[ScheduleConflict], Field(min_length=0)] = Field(
        default=..., alias="conflicts"
    )
    gap_minutes: Annotated[int, Field(ge=1)] | None = Field(default=..., alias="gapMinutes")
    diff: Annotated[list[TaskDiff], Field(min_length=0)] = Field(default=..., alias="diff")


class PlanVersion(ApiResponse):
    name: ShortText | None | MISSING = Field(default=MISSING, alias="name")
    user_instruction: QuestionText | None | MISSING = Field(
        default=MISSING, alias="userInstruction"
    )
    strategy_summary: ReasonText | None | MISSING = Field(default=MISSING, alias="strategySummary")
    thinking_steps: Annotated[list[ShortText], Field(min_length=0, max_length=8)] | MISSING = Field(
        default=MISSING, alias="thinkingSteps"
    )
    id: Identifier = Field(default=..., alias="id")
    status: PlanVersionStatus = Field(default=..., alias="status")
    version_number: Annotated[int, Field(ge=1)] = Field(default=..., alias="versionNumber")
    course_ids: Annotated[
        list[Identifier],
        AfterValidator(unique_items),
        Field(min_length=1, max_length=10, json_schema_extra={"uniqueItems": True}),
    ] = Field(default=..., alias="courseIds")
    base_plan_version_id: Identifier | None = Field(default=..., alias="basePlanVersionId")
    confirmed_at: Timestamp = Field(default=..., alias="confirmedAt")
    tasks: Annotated[list[StudyTask], Field(min_length=0)] = Field(default=..., alias="tasks")


class SearchResponse(ApiResponse):
    items: Annotated[list[SearchHit], Field(min_length=0, max_length=10)] = Field(
        default=..., alias="items"
    )
    total: Annotated[int, Field(ge=0, le=30)] = Field(default=..., alias="total")


class TaskProgressResponse(ApiResponse):
    task: StudyTask = Field(default=..., alias="task")
    input_revision: Revision = Field(default=..., alias="inputRevision")
    plan_impact: PlanImpact = Field(default=..., alias="planImpact")


class AvailabilityMutationResponse(ApiResponse):
    availability: Availability = Field(default=..., alias="availability")
    input_revision: Revision = Field(default=..., alias="inputRevision")
    plan_impact: PlanImpact = Field(default=..., alias="planImpact")


class CourseQuestion(ApiResponse):
    id: Identifier = Field(default=..., alias="id")
    course_id: Identifier = Field(default=..., alias="courseId")
    question: QuestionText = Field(default=..., alias="question")
    answer_parts: Annotated[list[AnswerPart], Field(min_length=0)] = Field(
        default=..., alias="answerParts"
    )
    limitations: Annotated[list[ReasonText], Field(min_length=0)] = Field(
        default=..., alias="limitations"
    )
    created_at: Timestamp = Field(default=..., alias="createdAt")


class CurrentPlanResponse(ApiResponse):
    plan: PlanVersion | None = Field(default=..., alias="plan")


class JobList(ApiResponse):
    items: Annotated[list[Job], Field(min_length=0)] = Field(default=..., alias="items")
    total: Annotated[int, Field(ge=0)] = Field(default=..., alias="total")


class Overview(ApiResponse):
    today: LocalDate = Field(default=..., alias="today")
    input_revision: Revision = Field(default=..., alias="inputRevision")
    courses: Annotated[list[Course], Field(min_length=0, max_length=10)] = Field(
        default=..., alias="courses"
    )
    current_plan: PlanVersionSummary | None = Field(default=..., alias="currentPlan")
    today_tasks: Annotated[list[StudyTask], Field(min_length=0)] = Field(
        default=..., alias="todayTasks"
    )
    progress: Annotated[list[CourseProgress], Field(min_length=0)] = Field(
        default=..., alias="progress"
    )
    jobs: Annotated[list[Job], Field(min_length=0)] = Field(default=..., alias="jobs")


class PlanConfirmationResponse(ApiResponse):
    plan: PlanVersion = Field(default=..., alias="plan")
    input_revision: Revision = Field(default=..., alias="inputRevision")


class QuestionFeedbackResponse(ApiResponse):
    feedback_id: Identifier = Field(default=..., alias="feedbackId")
    question_id: Identifier = Field(default=..., alias="questionId")
    validity: QuestionValidity = Field(default=..., alias="validity")
    result: AssessmentResult = Field(default=..., alias="result")


class Api01HeaderParams(ApiRequest):
    origin: str = Field(default=..., alias="Origin")


class Api02HeaderParams(ApiRequest):
    origin: str = Field(default=..., alias="Origin")


class Api03HeaderParams(ApiRequest):
    origin: str = Field(default=..., alias="Origin")
    x_csrf_token: Annotated[str, Field(min_length=1)] = Field(default=..., alias="X-CSRF-Token")


class Api05HeaderParams(ApiRequest):
    origin: str = Field(default=..., alias="Origin")
    x_csrf_token: Annotated[str, Field(min_length=1)] = Field(default=..., alias="X-CSRF-Token")


class Api06HeaderParams(ApiRequest):
    origin: str = Field(default=..., alias="Origin")
    x_csrf_token: Annotated[str, Field(min_length=1)] = Field(default=..., alias="X-CSRF-Token")


class Api09HeaderParams(ApiRequest):
    origin: str = Field(default=..., alias="Origin")
    x_csrf_token: Annotated[str, Field(min_length=1)] = Field(default=..., alias="X-CSRF-Token")


class Api10PathParams(ApiRequest):
    course_id: Identifier = Field(default=..., alias="courseId")


class Api11PathParams(ApiRequest):
    course_id: Identifier = Field(default=..., alias="courseId")


class Api11HeaderParams(ApiRequest):
    origin: str = Field(default=..., alias="Origin")
    x_csrf_token: Annotated[str, Field(min_length=1)] = Field(default=..., alias="X-CSRF-Token")


class Api54PathParams(ApiRequest):
    course_id: Identifier = Field(default=..., alias="courseId")


class Api54HeaderParams(ApiRequest):
    origin: str = Field(default=..., alias="Origin")
    x_csrf_token: Annotated[str, Field(min_length=1)] = Field(default=..., alias="X-CSRF-Token")
    x_delete_token: Annotated[str, Field(min_length=1)] = Field(default=..., alias="X-Delete-Token")
    idempotency_key: IdempotencyKey = Field(default=..., alias="Idempotency-Key")


class Api13HeaderParams(ApiRequest):
    origin: str = Field(default=..., alias="Origin")
    x_csrf_token: Annotated[str, Field(min_length=1)] = Field(default=..., alias="X-CSRF-Token")


class Api14HeaderParams(ApiRequest):
    origin: str = Field(default=..., alias="Origin")
    x_csrf_token: Annotated[str, Field(min_length=1)] = Field(default=..., alias="X-CSRF-Token")


class Api15QueryParams(ApiRequest):
    limit: Annotated[int, Field(ge=1, le=100)] = Field(default=50, alias="limit")
    offset: Annotated[int, Field(ge=0)] = Field(default=0, alias="offset")
    status: ConsentStatus | MISSING = Field(default=MISSING, alias="status")


class Api16PathParams(ApiRequest):
    id: Identifier = Field(default=..., alias="id")


class Api16HeaderParams(ApiRequest):
    origin: str = Field(default=..., alias="Origin")
    x_csrf_token: Annotated[str, Field(min_length=1)] = Field(default=..., alias="X-CSRF-Token")


class Api17PathParams(ApiRequest):
    course_id: Identifier = Field(default=..., alias="courseId")


class Api17HeaderParams(ApiRequest):
    origin: str = Field(default=..., alias="Origin")
    x_csrf_token: Annotated[str, Field(min_length=1)] = Field(default=..., alias="X-CSRF-Token")


class Api18PathParams(ApiRequest):
    course_id: Identifier = Field(default=..., alias="courseId")


class Api19PathParams(ApiRequest):
    id: Identifier = Field(default=..., alias="id")


class Api19HeaderParams(ApiRequest):
    range: Annotated[str, Field(min_length=1)] | MISSING = Field(default=MISSING, alias="Range")


class Api20PathParams(ApiRequest):
    id: Identifier = Field(default=..., alias="id")


class Api20QueryParams(ApiRequest):
    from_page: Annotated[int, Field(ge=1, le=50)] = Field(default=..., alias="fromPage")
    to_page: Annotated[int, Field(ge=1, le=50)] = Field(default=..., alias="toPage")


class Api21PathParams(ApiRequest):
    course_id: Identifier = Field(default=..., alias="courseId")


class Api21QueryParams(ApiRequest):
    included: bool | MISSING = Field(default=MISSING, alias="included")


class Api22PathParams(ApiRequest):
    course_id: Identifier = Field(default=..., alias="courseId")


class Api22HeaderParams(ApiRequest):
    origin: str = Field(default=..., alias="Origin")
    x_csrf_token: Annotated[str, Field(min_length=1)] = Field(default=..., alias="X-CSRF-Token")


class Api23PathParams(ApiRequest):
    id: Identifier = Field(default=..., alias="id")


class Api23HeaderParams(ApiRequest):
    origin: str = Field(default=..., alias="Origin")
    x_csrf_token: Annotated[str, Field(min_length=1)] = Field(default=..., alias="X-CSRF-Token")


class Api24PathParams(ApiRequest):
    course_id: Identifier = Field(default=..., alias="courseId")


class Api24HeaderParams(ApiRequest):
    origin: str = Field(default=..., alias="Origin")
    x_csrf_token: Annotated[str, Field(min_length=1)] = Field(default=..., alias="X-CSRF-Token")


class Api25PathParams(ApiRequest):
    chunk_id: Identifier = Field(default=..., alias="chunkId")


class Api26PathParams(ApiRequest):
    course_id: Identifier = Field(default=..., alias="courseId")


class Api26HeaderParams(ApiRequest):
    origin: str = Field(default=..., alias="Origin")
    x_csrf_token: Annotated[str, Field(min_length=1)] = Field(default=..., alias="X-CSRF-Token")


class Api27PathParams(ApiRequest):
    course_id: Identifier = Field(default=..., alias="courseId")


class Api27HeaderParams(ApiRequest):
    origin: str = Field(default=..., alias="Origin")
    x_csrf_token: Annotated[str, Field(min_length=1)] = Field(default=..., alias="X-CSRF-Token")


class Api28PathParams(ApiRequest):
    course_id: Identifier = Field(default=..., alias="courseId")


class Api28QueryParams(ApiRequest):
    limit: Annotated[int, Field(ge=1, le=100)] = Field(default=50, alias="limit")
    offset: Annotated[int, Field(ge=0)] = Field(default=0, alias="offset")
    kind: AssessmentKind | MISSING = Field(default=MISSING, alias="kind")
    status: AssessmentStatus | MISSING = Field(default=MISSING, alias="status")


class Api29PathParams(ApiRequest):
    assessment_id: Identifier = Field(default=..., alias="assessmentId")


class Api30PathParams(ApiRequest):
    assessment_id: Identifier = Field(default=..., alias="assessmentId")


class Api30HeaderParams(ApiRequest):
    origin: str = Field(default=..., alias="Origin")
    x_csrf_token: Annotated[str, Field(min_length=1)] = Field(default=..., alias="X-CSRF-Token")


class Api31PathParams(ApiRequest):
    assessment_id: Identifier = Field(default=..., alias="assessmentId")


class Api32PathParams(ApiRequest):
    assessment_id: Identifier = Field(default=..., alias="assessmentId")
    question_id: Identifier = Field(default=..., alias="questionId")


class Api32HeaderParams(ApiRequest):
    origin: str = Field(default=..., alias="Origin")
    x_csrf_token: Annotated[str, Field(min_length=1)] = Field(default=..., alias="X-CSRF-Token")


class Api33PathParams(ApiRequest):
    course_id: Identifier = Field(default=..., alias="courseId")


class Api34PathParams(ApiRequest):
    id: Identifier = Field(default=..., alias="id")


class Api34HeaderParams(ApiRequest):
    origin: str = Field(default=..., alias="Origin")
    x_csrf_token: Annotated[str, Field(min_length=1)] = Field(default=..., alias="X-CSRF-Token")


class Api35QueryParams(ApiRequest):
    limit: Annotated[int, Field(ge=1, le=100)] = Field(default=50, alias="limit")
    offset: Annotated[int, Field(ge=0)] = Field(default=0, alias="offset")
    status: JobStatus | MISSING = Field(default=MISSING, alias="status")
    kind: JobKind | MISSING = Field(default=MISSING, alias="kind")
    course_id: Identifier | MISSING = Field(default=MISSING, alias="courseId")


class Api36PathParams(ApiRequest):
    job_id: Identifier = Field(default=..., alias="jobId")


class Api37PathParams(ApiRequest):
    job_id: Identifier = Field(default=..., alias="jobId")


class Api37HeaderParams(ApiRequest):
    origin: str = Field(default=..., alias="Origin")
    x_csrf_token: Annotated[str, Field(min_length=1)] = Field(default=..., alias="X-CSRF-Token")


class Api38PathParams(ApiRequest):
    job_id: Identifier = Field(default=..., alias="jobId")


class Api38HeaderParams(ApiRequest):
    origin: str = Field(default=..., alias="Origin")
    x_csrf_token: Annotated[str, Field(min_length=1)] = Field(default=..., alias="X-CSRF-Token")


class Api39PathParams(ApiRequest):
    id: Identifier = Field(default=..., alias="id")


class Api39HeaderParams(ApiRequest):
    origin: str = Field(default=..., alias="Origin")
    x_csrf_token: Annotated[str, Field(min_length=1)] = Field(default=..., alias="X-CSRF-Token")


class Api40HeaderParams(ApiRequest):
    origin: str = Field(default=..., alias="Origin")
    x_csrf_token: Annotated[str, Field(min_length=1)] = Field(default=..., alias="X-CSRF-Token")


class Api42QueryParams(ApiRequest):
    limit: Annotated[int, Field(ge=1, le=100)] = Field(default=50, alias="limit")
    offset: Annotated[int, Field(ge=0)] = Field(default=0, alias="offset")
    status: PlanDraftStatus | MISSING = Field(default=MISSING, alias="status")


class Api41PathParams(ApiRequest):
    id: Identifier = Field(default=..., alias="id")


class Api43PathParams(ApiRequest):
    id: Identifier = Field(default=..., alias="id")


class Api43HeaderParams(ApiRequest):
    origin: str = Field(default=..., alias="Origin")
    x_csrf_token: Annotated[str, Field(min_length=1)] = Field(default=..., alias="X-CSRF-Token")


class Api44PathParams(ApiRequest):
    id: Identifier = Field(default=..., alias="id")


class Api44HeaderParams(ApiRequest):
    origin: str = Field(default=..., alias="Origin")
    x_csrf_token: Annotated[str, Field(min_length=1)] = Field(default=..., alias="X-CSRF-Token")


class Api45PathParams(ApiRequest):
    id: Identifier = Field(default=..., alias="id")


class Api45HeaderParams(ApiRequest):
    origin: str = Field(default=..., alias="Origin")
    x_csrf_token: Annotated[str, Field(min_length=1)] = Field(default=..., alias="X-CSRF-Token")


class Api47QueryParams(ApiRequest):
    limit: Annotated[int, Field(ge=1, le=100)] = Field(default=50, alias="limit")
    offset: Annotated[int, Field(ge=0)] = Field(default=0, alias="offset")


class Api48PathParams(ApiRequest):
    id: Identifier = Field(default=..., alias="id")


class Api49PathParams(ApiRequest):
    task_key: Identifier = Field(default=..., alias="taskKey")


class Api49HeaderParams(ApiRequest):
    origin: str = Field(default=..., alias="Origin")
    x_csrf_token: Annotated[str, Field(min_length=1)] = Field(default=..., alias="X-CSRF-Token")


class Api50QueryParams(ApiRequest):
    course_id: Identifier | MISSING = Field(default=MISSING, alias="courseId")


class Api51PathParams(ApiRequest):
    course_id: Identifier = Field(default=..., alias="courseId")


class Api51HeaderParams(ApiRequest):
    origin: str = Field(default=..., alias="Origin")
    x_csrf_token: Annotated[str, Field(min_length=1)] = Field(default=..., alias="X-CSRF-Token")


class Api52PathParams(ApiRequest):
    id: Identifier = Field(default=..., alias="id")


class Api53PathParams(ApiRequest):
    course_id: Identifier = Field(default=..., alias="courseId")


class Api55PathParams(ApiRequest):
    id: Identifier = Field(default=..., alias="id")


class Api56PathParams(ApiRequest):
    id: Identifier = Field(default=..., alias="id")


class Api56HeaderParams(ApiRequest):
    origin: str = Field(default=..., alias="Origin")
    x_csrf_token: Annotated[str, Field(min_length=1)] = Field(default=..., alias="X-CSRF-Token")
    x_delete_token: Annotated[str, Field(min_length=1)] = Field(default=..., alias="X-Delete-Token")
    idempotency_key: IdempotencyKey = Field(default=..., alias="Idempotency-Key")


class Api57PathParams(ApiRequest):
    assessment_id: Identifier = Field(default=..., alias="assessmentId")
    id: Identifier = Field(default=..., alias="id")


class Api58PathParams(ApiRequest):
    assessment_id: Identifier = Field(default=..., alias="assessmentId")
    id: Identifier = Field(default=..., alias="id")


class Api58HeaderParams(ApiRequest):
    origin: str = Field(default=..., alias="Origin")
    x_csrf_token: Annotated[str, Field(min_length=1)] = Field(default=..., alias="X-CSRF-Token")
    x_delete_token: Annotated[str, Field(min_length=1)] = Field(default=..., alias="X-Delete-Token")
    idempotency_key: IdempotencyKey = Field(default=..., alias="Idempotency-Key")


class Api60HeaderParams(ApiRequest):
    origin: str = Field(default=..., alias="Origin")
    x_csrf_token: Annotated[str, Field(min_length=1)] = Field(default=..., alias="X-CSRF-Token")


class Api61PathParams(ApiRequest):
    id: Identifier = Field(default=..., alias="id")


class Api61QueryParams(ApiRequest):
    limit: Annotated[int, Field(ge=1, le=100)] = Field(default=50, alias="limit")
    offset: Annotated[int, Field(ge=0)] = Field(default=0, alias="offset")
    page: Annotated[int, Field(ge=1, le=50)] | MISSING = Field(default=MISSING, alias="page")


class Api62PathParams(ApiRequest):
    id: Identifier = Field(default=..., alias="id")


class Api62HeaderParams(ApiRequest):
    origin: str = Field(default=..., alias="Origin")
    x_csrf_token: Annotated[str, Field(min_length=1)] = Field(default=..., alias="X-CSRF-Token")


class Api63PathParams(ApiRequest):
    id: Identifier = Field(default=..., alias="id")


class Api63HeaderParams(ApiRequest):
    origin: str = Field(default=..., alias="Origin")
    x_csrf_token: Annotated[str, Field(min_length=1)] = Field(default=..., alias="X-CSRF-Token")


class Api64PathParams(ApiRequest):
    id: Identifier = Field(default=..., alias="id")


class Api64HeaderParams(ApiRequest):
    origin: str = Field(default=..., alias="Origin")
    x_csrf_token: Annotated[str, Field(min_length=1)] = Field(default=..., alias="X-CSRF-Token")
    if_match: Annotated[str, Field(pattern='^"[1-9][0-9]*"$')] = Field(
        default=..., alias="If-Match"
    )


class Api66PathParams(ApiRequest):
    assessment_id: Identifier = Field(default=..., alias="assessmentId")


class Api66HeaderParams(ApiRequest):
    origin: str = Field(default=..., alias="Origin")
    x_csrf_token: Annotated[str, Field(min_length=1)] = Field(alias="X-CSRF-Token")
