"""Store account-scoped learning and display preferences."""

import sqlalchemy as sa
from alembic import op

revision = "0016_user_preferences"
down_revision = "0015_course_questions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "user_preferences",
        sa.Column(
            "user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
        ),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("learning_mode", sa.String(8), nullable=False),
        sa.Column("auto_sprint_days", sa.Integer(), nullable=False),
        sa.Column("preferred_task_minutes", sa.Integer(), nullable=False),
        sa.Column("theme", sa.String(6), nullable=False),
        sa.Column("font_size", sa.Integer(), nullable=False),
        sa.CheckConstraint("revision >= 1", name="ck_user_preferences_revision"),
        sa.CheckConstraint(
            "learning_mode IN ('focus', 'fragment', 'sprint')",
            name="ck_user_preferences_learning_mode",
        ),
        sa.CheckConstraint(
            "auto_sprint_days BETWEEN 0 AND 30", name="ck_user_preferences_auto_sprint_days"
        ),
        sa.CheckConstraint(
            "preferred_task_minutes BETWEEN 15 AND 120",
            name="ck_user_preferences_preferred_task_minutes",
        ),
        sa.CheckConstraint(
            "theme IN ('light', 'dark', 'system')", name="ck_user_preferences_theme"
        ),
        sa.CheckConstraint("font_size BETWEEN 12 AND 24", name="ck_user_preferences_font_size"),
    )


def downgrade() -> None:
    op.drop_table("user_preferences")
