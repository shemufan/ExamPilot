from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.domain.contract_types import (
    AssessmentKind,
    AssessmentStatus,
    JsonDetails,
    OptionId,
    QuestionValidity,
)
from app.infrastructure.db.session import Base


class AssessmentJobRow(Base):
    __tablename__ = "assessment_jobs"
    __table_args__ = (
        CheckConstraint(
            "question_count BETWEEN 1 AND 20", name="ck_assessment_jobs_question_count"
        ),
    )

    job_id: Mapped[str] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("jobs.id", ondelete="CASCADE"), primary_key=True
    )
    course_id: Mapped[str] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("courses.id", ondelete="CASCADE"), index=True
    )
    kind: Mapped[AssessmentKind] = mapped_column(String(12))
    question_count: Mapped[int]
    knowledge_point_ids: Mapped[list[str]] = mapped_column(JSONB)
    course_revision: Mapped[int]
    evidence_hash: Mapped[str] = mapped_column(String(64))


class AssessmentRow(Base):
    __tablename__ = "assessments"
    __table_args__ = (
        Index("ix_assessments_course_created", "course_id", "created_at", "id"),
        CheckConstraint(
            "status IN ('ready', 'submitted', 'deleted')", name="ck_assessments_status"
        ),
        CheckConstraint("question_count BETWEEN 1 AND 20", name="ck_assessments_question_count"),
    )

    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True)
    retake_of_id: Mapped[str | None] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("assessments.id", ondelete="CASCADE"), index=True
    )
    job_id: Mapped[str | None] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("jobs.id", ondelete="CASCADE"), unique=True
    )
    course_id: Mapped[str] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("courses.id", ondelete="CASCADE")
    )
    kind: Mapped[AssessmentKind] = mapped_column(String(12))
    status: Mapped[AssessmentStatus] = mapped_column(String(12))
    question_count: Mapped[int]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revision: Mapped[int]


class AssessmentQuestionRow(Base):
    __tablename__ = "assessment_questions"
    __table_args__ = (
        UniqueConstraint("assessment_id", "position"),
        CheckConstraint("correct_option_id IN ('A', 'B', 'C', 'D')", name="ck_assessment_option"),
        CheckConstraint(
            "validity IN ('valid', 'pending_review', 'invalid')", name="ck_assessment_validity"
        ),
    )

    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True)
    assessment_id: Mapped[str] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("assessments.id", ondelete="CASCADE")
    )
    # A published question retains the original point ID even after the point is deleted.
    knowledge_point_id: Mapped[str] = mapped_column(Uuid(as_uuid=False), index=True)
    position: Mapped[int]
    stem: Mapped[str] = mapped_column(Text)
    options: Mapped[list[JsonDetails]] = mapped_column(JSONB)
    correct_option_id: Mapped[OptionId] = mapped_column(String(1))
    explanation: Mapped[str] = mapped_column(Text)
    sources: Mapped[list[JsonDetails]] = mapped_column(JSONB)
    validity: Mapped[QuestionValidity] = mapped_column(String(14))
    feedback_id: Mapped[str | None] = mapped_column(Uuid(as_uuid=False), unique=True)
    feedback_reason: Mapped[str | None] = mapped_column(Text)


class SubmissionRow(Base):
    __tablename__ = "assessment_submissions"

    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True)
    assessment_id: Mapped[str] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("assessments.id", ondelete="CASCADE"), unique=True
    )
    answers: Mapped[dict[str, OptionId]] = mapped_column(JSONB)
    submitted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class MasteryRow(Base):
    __tablename__ = "knowledge_mastery"

    knowledge_point_id: Mapped[str] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("knowledge_points.id", ondelete="CASCADE"), primary_key=True
    )
    measured_score: Mapped[float | None]
    sample_count: Mapped[int]
    measured_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    self_assessment: Mapped[float | None]
    self_assessed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revision: Mapped[int]
