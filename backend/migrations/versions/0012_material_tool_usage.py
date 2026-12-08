"""Enforce Job tool quotas and track returned evidence."""

import sqlalchemy as sa
from alembic import op

revision = "0012_material_tool_usage"
down_revision = "0011_knowledge_edit_history"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("jobs", sa.Column("tool_calls", sa.Integer(), server_default="0", nullable=False))
    op.create_check_constraint("ck_jobs_tool_calls", "jobs", "tool_calls BETWEEN 0 AND 30")
    op.create_table(
        "job_tool_evidence",
        sa.Column(
            "job_id", sa.Uuid(), sa.ForeignKey("jobs.id", ondelete="CASCADE"), primary_key=True
        ),
        sa.Column("generation", sa.Integer(), primary_key=True),
        sa.Column("chunk_id", sa.Uuid(), primary_key=True),
    )


def downgrade() -> None:
    op.drop_table("job_tool_evidence")
    op.drop_constraint("ck_jobs_tool_calls", "jobs", type_="check")
    op.drop_column("jobs", "tool_calls")
