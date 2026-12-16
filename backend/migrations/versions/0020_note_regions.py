"""Store ordered highlight rectangles alongside notes."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0020_note_regions"
down_revision = "0019_completion_undo"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_constraint("ck_material_notes_quote", "material_notes", type_="check")
    op.add_column("material_notes", sa.Column("regions", JSONB(), nullable=True))


def downgrade() -> None:
    if op.get_bind().scalar(
        sa.text(
            "SELECT EXISTS (SELECT 1 FROM material_notes "
            "WHERE quote = '' OR jsonb_array_length(regions) > 0)"
        )
    ):
        raise RuntimeError("Export and reconcile annotated notes before downgrade.")
    op.create_check_constraint("ck_material_notes_quote", "material_notes", "length(quote) >= 1")
    op.drop_column("material_notes", "regions")
