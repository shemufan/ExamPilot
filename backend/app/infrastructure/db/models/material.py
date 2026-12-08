from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, LargeBinary, String, Uuid, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.domain.contract_types import MaterialStatus
from app.infrastructure.db.session import Base


class MaterialRow(Base):
    __tablename__ = "materials"
    __table_args__ = (
        CheckConstraint("size_bytes BETWEEN 1 AND 20971520", name="ck_materials_size"),
        CheckConstraint("page_count BETWEEN 1 AND 50", name="ck_materials_pages"),
        Index(
            "uq_materials_active_course_sha256",
            "course_id",
            "sha256",
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
    )

    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True)
    user_id: Mapped[str] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("users.id", ondelete="CASCADE")
    )
    course_id: Mapped[str] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("courses.id", ondelete="CASCADE")
    )
    file_name: Mapped[str] = mapped_column(String(2000))
    sha256: Mapped[bytes] = mapped_column(LargeBinary(32))
    size_bytes: Mapped[int]
    page_count: Mapped[int]
    status: Mapped[MaterialStatus] = mapped_column(String(16))
    revision: Mapped[int]
    unparsed_pages: Mapped[list[int]] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    file_removed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
