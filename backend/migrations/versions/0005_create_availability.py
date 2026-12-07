"""Store each user's weekly availability and date overrides."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0005_create_availability"
down_revision = "0004_create_courses"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "user_availability",
        sa.Column(
            "user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
        ),
        sa.Column("revision", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("timezone", sa.String(100), nullable=False),
        sa.Column("planning_start_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("daily_limit_minutes", sa.Integer(), nullable=False),
        sa.Column("weekly_slots", JSONB(), nullable=False),
        sa.Column("date_overrides", JSONB(), nullable=False),
        sa.CheckConstraint("revision >= 1", name="ck_user_availability_revision"),
        sa.CheckConstraint(
            "daily_limit_minutes BETWEEN 0 AND 1440", name="ck_user_availability_limit"
        ),
        sa.CheckConstraint(
            "jsonb_typeof(weekly_slots) = 'array'", name="ck_user_availability_weekly"
        ),
        sa.CheckConstraint(
            "jsonb_typeof(date_overrides) = 'array'", name="ck_user_availability_dates"
        ),
    )


def downgrade() -> None:
    op.drop_table("user_availability")
