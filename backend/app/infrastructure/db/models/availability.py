from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, String, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.domain.contract_types import JsonDetails
from app.infrastructure.db.models.user import UserRow
from app.infrastructure.db.session import Base


class AvailabilityRow(Base):
    __tablename__ = "user_availability"
    __table_args__ = (
        CheckConstraint("revision >= 1", name="ck_user_availability_revision"),
        CheckConstraint(
            "daily_limit_minutes BETWEEN 0 AND 1440", name="ck_user_availability_limit"
        ),
        CheckConstraint("jsonb_typeof(weekly_slots) = 'array'", name="ck_user_availability_weekly"),
        CheckConstraint(
            "jsonb_typeof(date_overrides) = 'array'", name="ck_user_availability_dates"
        ),
    )

    user_id: Mapped[str] = mapped_column(
        ForeignKey(UserRow.__table__.c.id, ondelete="CASCADE"), primary_key=True
    )
    revision: Mapped[int] = mapped_column(server_default=text("1"))
    timezone: Mapped[str] = mapped_column(String(100))
    planning_start_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    daily_limit_minutes: Mapped[int]
    weekly_slots: Mapped[list[JsonDetails]] = mapped_column(JSONB)
    date_overrides: Mapped[list[JsonDetails]] = mapped_column(JSONB)
