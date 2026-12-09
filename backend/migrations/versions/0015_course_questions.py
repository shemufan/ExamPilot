"""Persist course questions and their published answers."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0015_course_questions"
down_revision = "0014_plans"
branch_labels = None
depends_on = None


def _job_check(kinds: str) -> None:
    op.drop_constraint("ck_jobs_kind_input", "jobs", type_="check")
    op.create_check_constraint(
        "ck_jobs_kind_input",
        "jobs",
        "(kind = 'material_processing' AND material_id IS NOT NULL "
        "AND material_revision IS NOT NULL)"
        f" OR (kind IN ({kinds}) AND material_id IS NULL AND material_revision IS NULL)",
    )


def upgrade() -> None:
    _job_check("'assessment_generation', 'plan_generation', 'replan', 'course_question'")
    op.create_table(
        "course_questions",
        sa.Column(
            "job_id", sa.Uuid(), sa.ForeignKey("jobs.id", ondelete="CASCADE"), primary_key=True
        ),
        sa.Column("id", sa.Uuid(), nullable=False, unique=True),
        sa.Column(
            "course_id", sa.Uuid(), sa.ForeignKey("courses.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("course_revision", sa.Integer(), nullable=False),
        sa.Column("question", sa.String(1000), nullable=False),
        sa.Column("stage", sa.String(32), server_default="load_scope", nullable=False),
        sa.Column("answer", JSONB()),
        sa.Column("published_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint(
            "(published_at IS NULL) = (answer IS NULL)", name="ck_course_question_publication"
        ),
    )
    op.create_index("ix_course_questions_course_id", "course_questions", ["course_id"])


def downgrade() -> None:
    op.execute(
        "DELETE FROM idempotency_requests WHERE method = 'POST' AND ("
        "path LIKE '/api/courses/%/questions' OR path IN ("
        "SELECT '/api/jobs/' || id::text || '/retry' FROM jobs WHERE kind = 'course_question'"
        " UNION SELECT '/api/jobs/' || id::text || '/cancel' FROM jobs"
        " WHERE kind = 'course_question'))"
    )
    op.execute("DELETE FROM jobs WHERE kind = 'course_question'")
    op.drop_table("course_questions")
    _job_check("'assessment_generation', 'plan_generation', 'replan'")
