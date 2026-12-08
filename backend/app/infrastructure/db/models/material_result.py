from datetime import datetime

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    true,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.domain.contract_types import JsonDetails, KnowledgeOrigin
from app.infrastructure.db.session import Base


class MaterialPageRow(Base):
    __tablename__ = "material_pages"

    material_id: Mapped[str] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("materials.id", ondelete="CASCADE"), primary_key=True
    )
    page: Mapped[int] = mapped_column(primary_key=True)
    text: Mapped[str] = mapped_column(Text)


class MaterialChunkRow(Base):
    __tablename__ = "material_chunks"

    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True)
    material_id: Mapped[str] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("materials.id", ondelete="CASCADE"), index=True
    )
    page: Mapped[int]
    ordinal: Mapped[int]
    text: Mapped[str | None] = mapped_column(Text)
    embedding: Mapped[list[float] | None] = mapped_column(Vector(384))
    valid: Mapped[bool]


class KnowledgePointRow(Base):
    __tablename__ = "knowledge_points"
    __table_args__ = (
        UniqueConstraint("course_id", "normalized_key"),
        CheckConstraint("origin IN ('generated', 'manual')", name="ck_knowledge_points_origin"),
    )

    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True)
    course_id: Mapped[str] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("courses.id", ondelete="CASCADE")
    )
    normalized_key: Mapped[str] = mapped_column(String(64))
    title: Mapped[str] = mapped_column(String(120))
    chapter: Mapped[str] = mapped_column(String(120))
    description: Mapped[str] = mapped_column(String(2000))
    revision: Mapped[int]
    included: Mapped[bool] = mapped_column(server_default=true())
    origin: Mapped[KnowledgeOrigin] = mapped_column(String(9), server_default="generated")


class KnowledgeSourceRow(Base):
    __tablename__ = "knowledge_sources"

    knowledge_point_id: Mapped[str] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("knowledge_points.id", ondelete="CASCADE"), primary_key=True
    )
    chunk_id: Mapped[str] = mapped_column(
        Uuid(as_uuid=False),
        ForeignKey("material_chunks.id", ondelete="CASCADE"),
        primary_key=True,
        index=True,
    )
    current: Mapped[bool] = mapped_column(server_default=true())


class KnowledgeEditRow(Base):
    __tablename__ = "knowledge_edits"

    knowledge_point_id: Mapped[str] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("knowledge_points.id", ondelete="CASCADE"), primary_key=True
    )
    revision: Mapped[int] = mapped_column(primary_key=True)
    edited_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    before: Mapped[JsonDetails] = mapped_column(JSONB)
    after: Mapped[JsonDetails] = mapped_column(JSONB)


class MaterialCheckpointRow(Base):
    __tablename__ = "material_checkpoints"

    job_id: Mapped[str] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("jobs.id", ondelete="CASCADE"), primary_key=True
    )
    stage: Mapped[str] = mapped_column(String(32), primary_key=True)
    input_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    generation: Mapped[int]
    payload: Mapped[JsonDetails] = mapped_column(JSONB)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class MaterialEmbeddingRow(Base):
    __tablename__ = "material_staged_embeddings"

    job_id: Mapped[str] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("jobs.id", ondelete="CASCADE"), primary_key=True
    )
    chunk_id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True)
    vector: Mapped[list[float]] = mapped_column(Vector(384))


class AiSlotRow(Base):
    __tablename__ = "ai_slots"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    job_id: Mapped[str | None] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("jobs.id", ondelete="SET NULL"), unique=True
    )
    lease_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
