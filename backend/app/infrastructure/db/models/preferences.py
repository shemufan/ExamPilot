from sqlalchemy import CheckConstraint, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from app.infrastructure.db.models.user import UserRow
from app.infrastructure.db.session import Base


class PreferencesRow(Base):
    __tablename__ = "user_preferences"
    __table_args__ = (
        CheckConstraint("revision >= 1", name="ck_user_preferences_revision"),
        CheckConstraint(
            "learning_mode IN ('focus', 'fragment', 'sprint')",
            name="ck_user_preferences_learning_mode",
        ),
        CheckConstraint(
            "auto_sprint_days BETWEEN 0 AND 30", name="ck_user_preferences_auto_sprint_days"
        ),
        CheckConstraint(
            "preferred_task_minutes BETWEEN 15 AND 120",
            name="ck_user_preferences_preferred_task_minutes",
        ),
        CheckConstraint("theme IN ('light', 'dark', 'system')", name="ck_user_preferences_theme"),
        CheckConstraint("font_size BETWEEN 12 AND 24", name="ck_user_preferences_font_size"),
    )

    user_id: Mapped[str] = mapped_column(
        ForeignKey(UserRow.__table__.c.id, ondelete="CASCADE"), primary_key=True
    )
    revision: Mapped[int]
    learning_mode: Mapped[str] = mapped_column(String(8))
    auto_sprint_days: Mapped[int]
    preferred_task_minutes: Mapped[int]
    theme: Mapped[str] = mapped_column(String(6))
    font_size: Mapped[int]
