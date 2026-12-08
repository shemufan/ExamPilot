"""Persist knowledge point origin and review scope."""

import sqlalchemy as sa
from alembic import op

revision = "0010_knowledge_point_metadata"
down_revision = "0009_job_updated_at"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "knowledge_points",
        sa.Column("included", sa.Boolean(), server_default=sa.true(), nullable=False),
    )
    op.add_column(
        "knowledge_points",
        sa.Column("origin", sa.String(9), server_default="generated", nullable=False),
    )
    op.create_check_constraint(
        "ck_knowledge_points_origin", "knowledge_points", "origin IN ('generated', 'manual')"
    )


def downgrade() -> None:
    op.drop_constraint("ck_knowledge_points_origin", "knowledge_points", type_="check")
    op.drop_column("knowledge_points", "origin")
    op.drop_column("knowledge_points", "included")
