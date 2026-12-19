"""Shared domain scalar types and enums aligned with contracts/openapi.yaml."""

from datetime import date
from typing import Annotated, Literal

from pydantic import AfterValidator, AwareDatetime, Field, JsonValue, StringConstraints

from app.domain.validation import iana_timezone, whole_minute, whole_second

type AssessmentKind = Literal["diagnostic", "retest"]

type AssessmentStatus = Literal["ready", "submitted", "deleted"]

type ConsentPurpose = Literal[
    "material_processing",
    "assessment_generation",
    "plan_generation",
    "course_question",
    "ai_learning_v1",
]

type ConsentStatus = Literal["active", "revoked", "expired"]

type DailyMinutes = Annotated[int, Field(ge=0, le=1440)]

type DataCategory = Literal[
    "course_text",
    "source_metadata",
    "knowledge_summary",
    "mastery_summary",
    "exam_schedule",
    "availability",
    "task_progress",
    "user_question",
]

type DescriptionText = Annotated[
    str, StringConstraints(strip_whitespace=True), Field(min_length=0, max_length=2000)
]

type DiagnosticDecision = Literal["undecided", "deferred", "skipped", "participating", "completed"]

type ExecutionState = Literal["valid", "needs_adjustment", "unavailable"]

type Feasibility = Literal["feasible", "not_found", "proven_insufficient"]

type HttpErrorCode = Literal[
    "BAD_REQUEST",
    "INVALID_PDF",
    "UNAUTHENTICATED",
    "INVALID_CREDENTIALS",
    "FORBIDDEN",
    "CSRF_INVALID",
    "MODEL_CONSENT_REQUIRED",
    "MODEL_CONSENT_REVOKED",
    "NOT_FOUND",
    "USERNAME_TAKEN",
    "VERSION_CONFLICT",
    "STALE_DRAFT",
    "IDEMPOTENCY_CONFLICT",
    "INVALID_STATE",
    "DELETE_PREVIEW_STALE",
    "SCHEDULE_CONFLICT",
    "JOB_ALREADY_FINISHED",
    "FILE_TOO_LARGE",
    "UNSUPPORTED_MEDIA_TYPE",
    "INVALID_INPUT",
    "LIMIT_EXCEEDED",
    "INVALID_SOURCE",
    "INSUFFICIENT_EVIDENCE",
    "INVALID_ANSWERS",
    "DEPENDENCY_CYCLE",
    "RATE_LIMITED",
    "INTERNAL_ERROR",
    "SERVICE_UNAVAILABLE",
]

type IdempotencyKey = Annotated[str, Field(min_length=1, max_length=128)]

type Identifier = Annotated[str, Field(min_length=1, max_length=80, pattern="^[A-Za-z0-9_-]+$")]

type InitialRevision = Annotated[int, Field(ge=0)]

type JobErrorCode = Literal[
    "MODEL_TIMEOUT",
    "MODEL_UNAVAILABLE",
    "MODEL_OUTPUT_INVALID",
    "BUDGET_EXCEEDED",
    "INSUFFICIENT_EVIDENCE",
    "INVALID_SOURCE",
    "PDF_PARSE_FAILED",
    "EMBEDDING_FAILED",
    "INPUT_CHANGED",
    "MODEL_CONSENT_REQUIRED",
    "MODEL_CONSENT_REVOKED",
    "JOB_CANCELLED",
    "INTERNAL_ERROR",
]

type JobKind = Literal[
    "material_processing", "assessment_generation", "plan_generation", "replan", "course_question"
]

type JobStage = Literal[
    "validate",
    "parse_pages",
    "chunk_embed",
    "extract_knowledge",
    "validate_sources",
    "publish",
    "load_scope",
    "retrieve",
    "generate_questions",
    "validate_questions",
    "load_snapshot",
    "generate_tasks",
    "validate_tasks",
    "schedule",
    "save_draft",
    "generate_answer",
]

type JobStatus = Literal["pending", "running", "succeeded", "failed", "cancelled"]

type JsonDetails = dict[str, JsonValue]

type KnowledgeOrigin = Literal["generated", "manual"]

type LocalDate = date

type MaterialStatus = Literal["pending", "processing", "ready", "failed", "deleted"]

type MinuteTimestamp = Annotated[
    AwareDatetime,
    AfterValidator(whole_minute),
    Field(
        json_schema_extra={
            "pattern": "^\\d{4}-\\d{2}-\\d{2}T\\d{2}:\\d{2}:00(?:Z|[+-]\\d{2}:\\d{2})$"
        }
    ),
]

type Minutes = Annotated[int, Field(ge=1, le=1440)]

type Nickname = Annotated[
    str, StringConstraints(strip_whitespace=True), Field(min_length=1, max_length=50)
]

type OptionId = Literal["A", "B", "C", "D"]

type OptionText = Annotated[
    str, StringConstraints(strip_whitespace=True), Field(min_length=1, max_length=500)
]

type Password = Annotated[str, Field(min_length=8, max_length=128)]

type PlanDraftStatus = Literal["draft", "confirmed", "rejected"]

type PlanMode = Literal["initial", "replan", "manual_adjustment"]

type PlanVersionStatus = Literal["active", "superseded"]

type PlanningBasis = Literal["self_assessment", "measurement", "unknown"]

type Priority = Annotated[int, Field(ge=1, le=5)]

type QuestionText = Annotated[
    str, StringConstraints(strip_whitespace=True), Field(min_length=1, max_length=1000)
]

type QuestionValidity = Literal["valid", "pending_review", "invalid"]

type ReasonText = Annotated[
    str, StringConstraints(strip_whitespace=True), Field(min_length=1, max_length=2000)
]

type Revision = Annotated[int, Field(ge=1)]

type Score = Annotated[float, Field(ge=0, le=100, multiple_of=0.01)]

type ShortText = Annotated[
    str, StringConstraints(strip_whitespace=True), Field(min_length=1, max_length=120)
]

type TaskKind = Literal["review", "practice", "optional_diagnostic"]

type TaskStatus = Literal["not_started", "in_progress", "completed"]

type Timestamp = Annotated[
    AwareDatetime,
    AfterValidator(whole_second),
    Field(
        json_schema_extra={
            "pattern": "^\\d{4}-\\d{2}-\\d{2}T\\d{2}:\\d{2}:\\d{2}(?:Z|[+-]\\d{2}:\\d{2})$"
        }
    ),
]

type Timezone = Annotated[
    str,
    AfterValidator(iana_timezone),
    Field(min_length=1, max_length=100, json_schema_extra={"format": "iana-timezone"}),
]

type UnscheduledReason = Literal[
    "SOURCE_UNAVAILABLE",
    "COURSE_UNAVAILABLE",
    "DEPENDENCY_UNSCHEDULED",
    "FIXED_SLOT_CONFLICT",
    "NO_CONTIGUOUS_SLOT",
    "NO_TIME_BEFORE_EXAM",
    "DAILY_LIMIT_REACHED",
]

type Username = Annotated[
    str,
    StringConstraints(strip_whitespace=True),
    Field(min_length=3, max_length=32, pattern="^[A-Za-z0-9_]+$"),
]

type ViolationCode = Literal[
    "UNKNOWN_TASK",
    "DUPLICATE_TASK",
    "MISSING_REQUIRED_TASK",
    "INVALID_DURATION",
    "BEFORE_START",
    "OUTSIDE_AVAILABILITY",
    "TASK_OVERLAP",
    "BUSY_OVERLAP",
    "DAILY_LIMIT_EXCEEDED",
    "EXAM_DEADLINE",
    "DEPENDENCY_UNMET",
    "FIXED_SLOT_CONFLICT",
    "BLOCKED_TASK",
]
