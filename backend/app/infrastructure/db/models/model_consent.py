from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String, Uuid, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.domain.contract_types import ConsentPurpose, DataCategory
from app.infrastructure.db.models.user import UserRow
from app.infrastructure.db.session import Base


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
