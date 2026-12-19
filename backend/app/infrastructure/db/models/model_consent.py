from datetime import UTC, datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String, Uuid, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.domain.consent_scope import CATEGORIES, V1_PURPOSES
from app.domain.contract_types import ConsentPurpose, DataCategory
from app.infrastructure.db.models.user import UserRow
from app.infrastructure.db.session import Base

LONG_TERM_EXPIRY = datetime(9999, 1, 1, tzinfo=UTC)


class ModelConsentRow(Base):
    __tablename__ = "model_consents"
    __table_args__ = (
        CheckConstraint("expires_at > created_at", name="ck_model_consents_expiration"),
        Index("ix_model_consents_user_created_id", "user_id", text("created_at DESC"), "id"),
    )

    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey(UserRow.__table__.c.id, ondelete="CASCADE"))
    purpose: Mapped[ConsentPurpose] = mapped_column(String(32))
    course_ids: Mapped[list[str]] = mapped_column(JSONB)
    data_categories: Mapped[list[DataCategory]] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    def covers(self, purpose: ConsentPurpose, course_ids: list[str]) -> bool:
        if not course_ids or purpose not in V1_PURPOSES:
            return False
        required = set(CATEGORIES[purpose])
        granted = set(self.data_categories)
        if self.purpose == "ai_learning_v1":
            return (
                not self.course_ids
                and granted == set(CATEGORIES["ai_learning_v1"])
                and required <= granted
            )
        if self.purpose != purpose or granted != required:
            return False
        if not self.course_ids:
            return self.expires_at == LONG_TERM_EXPIRY
        if purpose == "plan_generation":
            return set(self.course_ids).issuperset(course_ids)
        return len(course_ids) == 1 and self.course_ids == course_ids
