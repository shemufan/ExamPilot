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
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.domain.contract_types import (
    JsonDetails,
    PlanDraftStatus,
    PlanMode,
    PlanVersionStatus,
    TaskStatus,
)
from app.infrastructure.db.models.job import JobRow
from app.infrastructure.db.models.user import UserRow
from app.infrastructure.db.session import Base


class PlanJobRow(Base):
    __tablename__ = "plan_jobs"

    job_id: Mapped[str] = mapped_column(
        ForeignKey(JobRow.__table__.c.id, ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[str] = mapped_column(
        ForeignKey(UserRow.__table__.c.id, ondelete="CASCADE"), index=True
    )
    input_revision: Mapped[int]
    course_ids: Mapped[list[str]] = mapped_column(JSONB)
    base_version_id: Mapped[str | None] = mapped_column(Uuid(as_uuid=False))
    snapshot: Mapped[JsonDetails] = mapped_column(JSONB)
    allowed_new_point_ids: Mapped[list[str]] = mapped_column(JSONB)
    plan_name: Mapped[str | None] = mapped_column(String(120), nullable=True, default=None)
    user_instruction: Mapped[str | None] = mapped_column(String(1000), nullable=True, default=None)
    scope_mode: Mapped[str | None] = mapped_column(String(16), nullable=True, default=None)


class PlanDraftRow(Base):
    __tablename__ = "plan_drafts"
    __table_args__ = (
        CheckConstraint("revision >= 1", name="ck_plan_draft_revision"),
        CheckConstraint(
            "mode IN ('initial', 'replan', 'manual_adjustment')", name="ck_plan_draft_mode"
        ),
        CheckConstraint(
            "status IN ('draft', 'confirmed', 'rejected')", name="ck_plan_draft_status"
        ),
        Index("ix_plan_draft_user_created", "user_id", "created_at", "id"),
    )

    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey(UserRow.__table__.c.id, ondelete="CASCADE"))
    job_id: Mapped[str | None] = mapped_column(
        ForeignKey(JobRow.__table__.c.id, ondelete="SET NULL"), unique=True
    )
    base_version_id: Mapped[str | None] = mapped_column(Uuid(as_uuid=False))
    course_ids: Mapped[list[str]] = mapped_column(JSONB)
    input_revision: Mapped[int]
    revision: Mapped[int]
    mode: Mapped[PlanMode] = mapped_column(String(20))
    status: Mapped[PlanDraftStatus] = mapped_column(String(12))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    schedule_input: Mapped[JsonDetails] = mapped_column(JSONB)
    schedule_result: Mapped[JsonDetails] = mapped_column(JSONB)
    source_refs: Mapped[dict[str, list[JsonDetails]]] = mapped_column(JSONB)
    name: Mapped[str | None] = mapped_column(String(120), nullable=True, default=None)
    user_instruction: Mapped[str | None] = mapped_column(String(1000), nullable=True, default=None)
    strategy_summary: Mapped[str | None] = mapped_column(Text, nullable=True, default=None)
    thinking_steps: Mapped[list[str] | None] = mapped_column(JSONB, nullable=True, default=None)


class PlanVersionRow(Base):
    __tablename__ = "plan_versions"
    __table_args__ = (
        CheckConstraint("status IN ('active', 'superseded')", name="ck_plan_version_status"),
        UniqueConstraint("user_id", "version_number"),
        Index(
            "uq_plan_active_user",
            "user_id",
            unique=True,
            postgresql_where=text("status = 'active'"),
        ),
    )

    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey(UserRow.__table__.c.id, ondelete="CASCADE"))
    draft_id: Mapped[str] = mapped_column(
        ForeignKey(PlanDraftRow.__table__.c.id, ondelete="CASCADE"), unique=True
    )
    base_version_id: Mapped[str | None] = mapped_column(Uuid(as_uuid=False))
    version_number: Mapped[int]
    status: Mapped[PlanVersionStatus] = mapped_column(String(12))
    course_ids: Mapped[list[str]] = mapped_column(JSONB)
    confirmed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    tasks: Mapped[list[JsonDetails]] = mapped_column(JSONB)
    name: Mapped[str | None] = mapped_column(String(120), nullable=True, default=None)
    user_instruction: Mapped[str | None] = mapped_column(String(1000), nullable=True, default=None)
    strategy_summary: Mapped[str | None] = mapped_column(Text, nullable=True, default=None)
    thinking_steps: Mapped[list[str] | None] = mapped_column(JSONB, nullable=True, default=None)


class PlanTaskProgressRow(Base):
    __tablename__ = "plan_task_progress"
    __table_args__ = (
        CheckConstraint("revision >= 1", name="ck_plan_progress_revision"),
        CheckConstraint(
            "(status = 'completed' AND remaining_minutes = 0 AND completed_at IS NOT NULL) OR "
            "(status IN ('not_started', 'in_progress') AND remaining_minutes BETWEEN 1 AND 1440 "
            "AND completed_at IS NULL)",
            name="ck_plan_progress_state",
        ),
    )

    user_id: Mapped[str] = mapped_column(
        ForeignKey(UserRow.__table__.c.id, ondelete="CASCADE"), primary_key=True
    )
    task_key: Mapped[str] = mapped_column(String(80), primary_key=True)
    status: Mapped[TaskStatus] = mapped_column(String(12))
    revision: Mapped[int]
    remaining_minutes: Mapped[int]
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    prior_in_progress_minutes: Mapped[int | None]


class PlanChatMessageRow(Base):
    __tablename__ = "plan_chat_messages"
    __table_args__ = (
        CheckConstraint("role IN ('user', 'assistant')", name="ck_plan_chat_message_role"),
        CheckConstraint("seq >= 1", name="ck_plan_chat_message_seq"),
        UniqueConstraint(
            "user_id",
            "thread_key",
            "client_turn_id",
            name="uq_plan_chat_user_thread_turn",
        ),
        Index("ix_plan_chat_user_thread_seq", "user_id", "thread_key", "seq"),
        Index("ix_plan_chat_plan_version", "plan_version_id"),
    )

    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey(UserRow.__table__.c.id, ondelete="CASCADE"))
    thread_key: Mapped[str] = mapped_column(String(80))
    plan_version_id: Mapped[str | None] = mapped_column(
        ForeignKey(PlanVersionRow.__table__.c.id, ondelete="CASCADE"), nullable=True
    )
    client_turn_id: Mapped[str] = mapped_column(String(80))
    role: Mapped[str] = mapped_column(String(12))
    content: Mapped[str] = mapped_column(Text)
    meta: Mapped[JsonDetails] = mapped_column(JSONB, default=dict)
    seq: Mapped[int]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
