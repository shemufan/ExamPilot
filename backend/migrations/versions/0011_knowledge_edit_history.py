"""Keep replaced knowledge sources and record edits."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0011_knowledge_edit_history"
down_revision = "0010_knowledge_point_metadata"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "knowledge_sources",
        sa.Column("current", sa.Boolean(), server_default=sa.true(), nullable=False),
    )
    op.create_table(
        "knowledge_edits",
        sa.Column(
            "knowledge_point_id",
            sa.Uuid(),
            sa.ForeignKey("knowledge_points.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("revision", sa.Integer(), primary_key=True),
        sa.Column("edited_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("before", JSONB(), nullable=False),
        sa.Column("after", JSONB(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("knowledge_edits")
    op.execute(sa.text('DELETE FROM knowledge_sources WHERE NOT "current"'))
    op.drop_column("knowledge_sources", "current")
