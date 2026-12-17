"""Allow independent retakes linked to the original assessment."""

import sqlalchemy as sa
from alembic import op

revision = "0018_assessment_retakes"
down_revision = "0017_material_notes"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("assessments", sa.Column("retake_of_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        "fk_retake_source",
        "assessments",
        "assessments",
        ["retake_of_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_index("ix_assessments_retake_of_id", "assessments", ["retake_of_id"])
    op.alter_column("assessments", "job_id", nullable=True)


def downgrade() -> None:
    if op.get_bind().scalar(
        sa.text("SELECT EXISTS (SELECT 1 FROM assessments WHERE job_id IS NULL)")
    ):
        raise RuntimeError("Retakes exist. Preserve their history before downgrading.")
    op.alter_column("assessments", "job_id", nullable=False)
    op.drop_index("ix_assessments_retake_of_id", table_name="assessments")
    op.drop_constraint("fk_retake_source", "assessments", type_="foreignkey")
    op.drop_column("assessments", "retake_of_id")
