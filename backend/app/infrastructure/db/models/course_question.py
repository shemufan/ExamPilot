from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, String, Uuid
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.domain.contract_types import JobStage, JsonDetails
from app.infrastructure.db.session import Base


class CourseQuestionRow(Base):
    __tablename__ = "course_questions"
    __table_args__ = (
        CheckConstraint(
            "(published_at IS NULL) = (answer IS NULL)",
            name="ck_course_question_publication",
        ),
    )

    job_id: Mapped[str] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("jobs.id", ondelete="CASCADE"), primary_key=True
    )
    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), unique=True)
    course_id: Mapped[str] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("courses.id", ondelete="CASCADE"), index=True
    )
    course_revision: Mapped[int]
    question: Mapped[str] = mapped_column(String(1000))
    stage: Mapped[JobStage] = mapped_column(String(32), server_default="load_scope")
    answer: Mapped[JsonDetails | None] = mapped_column(JSONB(none_as_null=True))
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
