"""Keep remaining work when a student checks off an in-progress task."""

import sqlalchemy as sa
from alembic import op

revision = "0019_completion_undo"
down_revision = "0018_question_snapshot"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "plan_task_progress", sa.Column("prior_in_progress_minutes", sa.Integer(), nullable=True)
    )


def downgrade() -> None:
    op.drop_column("plan_task_progress", "prior_in_progress_minutes")
