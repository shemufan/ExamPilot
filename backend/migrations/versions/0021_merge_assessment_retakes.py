"""Join the retake and study-flow schema revisions.

Both parent revisions may already be applied in existing development databases.
"""

revision = "0021_merge_assessment_retakes"
down_revision = ("0020_note_regions", "0018_assessment_retakes")
branch_labels = None
depends_on = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
