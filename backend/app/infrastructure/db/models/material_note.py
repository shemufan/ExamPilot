from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String, Uuid, desc
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.infrastructure.db.session import Base


class MaterialNoteRow(Base):
    __tablename__ = "material_notes"
    __table_args__ = (
        CheckConstraint("page BETWEEN 1 AND 50", name="ck_material_notes_page"),
        CheckConstraint("revision >= 1", name="ck_material_notes_revision"),
        CheckConstraint("length(text) >= 1", name="ck_material_notes_text"),
        Index("ix_material_notes_material_created", "material_id", desc("created_at"), "id"),
    )

    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True)
    material_id: Mapped[str] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("materials.id", ondelete="CASCADE")
    )
    page: Mapped[int]
    regions: Mapped[list[dict] | None] = mapped_column(JSONB(none_as_null=True))
    quote: Mapped[str] = mapped_column(String(500))
    text: Mapped[str] = mapped_column(String(2000))
    revision: Mapped[int]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
