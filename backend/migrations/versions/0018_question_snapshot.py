"""Preserve assessment questions when a student deletes a knowledge point."""

from alembic import op

revision = "0018_question_snapshot"
down_revision = "0017_material_notes"
branch_labels = None
depends_on = None

_FK = "assessment_questions_knowledge_point_id_fkey"


def upgrade() -> None:
    # Questions already snapshot all content. Their assessment still owns their lifecycle.
    op.drop_constraint(_FK, "assessment_questions", type_="foreignkey")


def downgrade() -> None:
    # Validation deliberately fails if restoring the old FK would lose historical answers.
    op.create_foreign_key(
        _FK,
        "assessment_questions",
        "knowledge_points",
        ["knowledge_point_id"],
        ["id"],
        ondelete="CASCADE",
    )
