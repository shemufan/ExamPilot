from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
    Uuid,
    false,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.domain.contract_types import JobStatus, JsonDetails
from app.infrastructure.db.session import Base


class JobRow(Base):
    __tablename__ = "jobs"
    __table_args__ = (
        UniqueConstraint("material_id", "material_revision", name="uq_jobs_material_revision"),
        Index("ix_jobs_queue", "status", "available_at", "id"),
        CheckConstraint("tool_calls BETWEEN 0 AND 30", name="ck_jobs_tool_calls"),
    )

    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True)
    material_id: Mapped[str] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("materials.id", ondelete="CASCADE")
    )
    material_revision: Mapped[int]
    consent_id: Mapped[str] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("model_consents.id", ondelete="CASCADE")
    )
    status: Mapped[JobStatus] = mapped_column(String(16))
    attempt: Mapped[int]
    generation: Mapped[int]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )
    available_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    lease_owner: Mapped[str | None] = mapped_column(String(80))
    lease_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error: Mapped[JsonDetails | None] = mapped_column(JSONB(none_as_null=True))
    cancel_requested: Mapped[bool] = mapped_column(server_default=false())
    spent_micros: Mapped[int] = mapped_column(server_default="0")
    tool_calls: Mapped[int] = mapped_column(server_default="0")


class JobToolEvidenceRow(Base):
    __tablename__ = "job_tool_evidence"

    job_id: Mapped[str] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("jobs.id", ondelete="CASCADE"), primary_key=True
    )
    generation: Mapped[int] = mapped_column(primary_key=True)
    chunk_id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True)
