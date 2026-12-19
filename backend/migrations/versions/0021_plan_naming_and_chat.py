"""Add custom plan names, user instructions, and AI strategy metadata to plans."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0021_plan_naming_and_chat"
down_revision = "0021_merge_assessment_retakes"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("plan_jobs", sa.Column("plan_name", sa.String(length=120), nullable=True))
    op.add_column("plan_jobs", sa.Column("user_instruction", sa.String(length=1000), nullable=True))
    op.add_column("plan_jobs", sa.Column("scope_mode", sa.String(length=16), nullable=True))

    op.add_column("plan_drafts", sa.Column("name", sa.String(length=120), nullable=True))
    op.add_column(
        "plan_drafts", sa.Column("user_instruction", sa.String(length=1000), nullable=True)
    )
    op.add_column("plan_drafts", sa.Column("strategy_summary", sa.Text(), nullable=True))
    op.add_column("plan_drafts", sa.Column("thinking_steps", JSONB(), nullable=True))

    op.add_column("plan_versions", sa.Column("name", sa.String(length=120), nullable=True))
    op.add_column(
        "plan_versions", sa.Column("user_instruction", sa.String(length=1000), nullable=True)
    )
    op.add_column("plan_versions", sa.Column("strategy_summary", sa.Text(), nullable=True))
    op.add_column("plan_versions", sa.Column("thinking_steps", JSONB(), nullable=True))


def downgrade() -> None:
    op.drop_column("plan_versions", "thinking_steps")
    op.drop_column("plan_versions", "strategy_summary")
    op.drop_column("plan_versions", "user_instruction")
    op.drop_column("plan_versions", "name")

    op.drop_column("plan_drafts", "thinking_steps")
    op.drop_column("plan_drafts", "strategy_summary")
    op.drop_column("plan_drafts", "user_instruction")
    op.drop_column("plan_drafts", "name")

    op.drop_column("plan_jobs", "scope_mode")
    op.drop_column("plan_jobs", "user_instruction")
    op.drop_column("plan_jobs", "plan_name")
