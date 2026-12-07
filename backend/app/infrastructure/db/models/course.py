from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String, Uuid, text
from sqlalchemy.orm import Mapped, mapped_column

from app.domain.contract_types import DiagnosticDecision
from app.infrastructure.db.models.user import UserRow
from app.infrastructure.db.session import Base


class CourseRow(Base):
    __tablename__ = "courses"
    __table_args__ = (
        CheckConstraint("priority BETWEEN 1 AND 5", name="ck_courses_priority"),
        Index("ix_courses_active_user_id", "user_id", postgresql_where=text("deleted_at IS NULL")),
    )

    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey(UserRow.__table__.c.id, ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[str] = mapped_column(String(2000))
    exam_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    priority: Mapped[int]
    revision: Mapped[int] = mapped_column(server_default=text("1"))
    diagnostic_decision: Mapped[DiagnosticDecision] = mapped_column(
        String(16), server_default="undecided"
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
