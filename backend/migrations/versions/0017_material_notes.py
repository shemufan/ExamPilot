"""Persist private notes anchored to published PDF pages."""

import sqlalchemy as sa
from alembic import op

revision = "0017_material_notes"
down_revision = "0016_user_preferences"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "material_notes",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "material_id",
            sa.Uuid(),
            sa.ForeignKey("materials.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("page", sa.Integer(), nullable=False),
        sa.Column("quote", sa.String(500), nullable=False),
        sa.Column("text", sa.String(2000), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("page BETWEEN 1 AND 50", name="ck_material_notes_page"),
        sa.CheckConstraint("revision >= 1", name="ck_material_notes_revision"),
        sa.CheckConstraint("length(quote) >= 1", name="ck_material_notes_quote"),
        sa.CheckConstraint("length(text) >= 1", name="ck_material_notes_text"),
    )
    op.create_index(
        "ix_material_notes_material_created",
        "material_notes",
        ["material_id", sa.text("created_at DESC"), "id"],
    )


def downgrade() -> None:
    op.execute(
        "DELETE FROM idempotency_requests WHERE method = 'POST' "
        "AND path LIKE '/api/materials/%/notes'"
    )
    op.drop_table("material_notes")
