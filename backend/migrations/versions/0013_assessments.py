"""Persist assessment jobs, published questions, submissions and mastery."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0013_assessments"
down_revision = "0012_material_tool_usage"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "jobs",
        sa.Column("kind", sa.String(24), nullable=False, server_default="material_processing"),
    )
    op.alter_column("jobs", "material_id", existing_type=sa.Uuid(), nullable=True)
    op.alter_column("jobs", "material_revision", existing_type=sa.Integer(), nullable=True)
    op.create_check_constraint(
        "ck_jobs_kind_input",
        "jobs",
        "(kind = 'material_processing' AND material_id IS NOT NULL "
        "AND material_revision IS NOT NULL) OR (kind = 'assessment_generation' "
        "AND material_id IS NULL AND material_revision IS NULL)",
    )
    op.create_table(
        "assessment_jobs",
        sa.Column(
            "job_id", sa.Uuid(), sa.ForeignKey("jobs.id", ondelete="CASCADE"), primary_key=True
        ),
        sa.Column(
            "course_id", sa.Uuid(), sa.ForeignKey("courses.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("kind", sa.String(12), nullable=False),
        sa.Column("question_count", sa.Integer(), nullable=False),
        sa.Column("knowledge_point_ids", JSONB(), nullable=False),
        sa.Column("course_revision", sa.Integer(), nullable=False),
        sa.Column("evidence_hash", sa.String(64), nullable=False),
        sa.CheckConstraint(
            "question_count BETWEEN 1 AND 20", name="ck_assessment_jobs_question_count"
        ),
    )
    op.create_index("ix_assessment_jobs_course_id", "assessment_jobs", ["course_id"])
    op.create_table(
        "assessments",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "job_id",
            sa.Uuid(),
            sa.ForeignKey("jobs.id", ondelete="CASCADE"),
            nullable=False,
            unique=True,
        ),
        sa.Column(
            "course_id", sa.Uuid(), sa.ForeignKey("courses.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("kind", sa.String(12), nullable=False),
        sa.Column("status", sa.String(12), nullable=False),
        sa.Column("question_count", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.CheckConstraint(
            "status IN ('ready', 'submitted', 'deleted')", name="ck_assessments_status"
        ),
        sa.CheckConstraint("question_count BETWEEN 1 AND 20", name="ck_assessments_question_count"),
    )
    op.create_index(
        "ix_assessments_course_created", "assessments", ["course_id", "created_at", "id"]
    )
    op.create_table(
        "assessment_questions",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "assessment_id",
            sa.Uuid(),
            sa.ForeignKey("assessments.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "knowledge_point_id",
            sa.Uuid(),
            sa.ForeignKey("knowledge_points.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("stem", sa.Text(), nullable=False),
        sa.Column("options", JSONB(), nullable=False),
        sa.Column("correct_option_id", sa.String(1), nullable=False),
        sa.Column("explanation", sa.Text(), nullable=False),
        sa.Column("sources", JSONB(), nullable=False),
        sa.Column("validity", sa.String(14), nullable=False),
        sa.Column("feedback_id", sa.Uuid(), unique=True),
        sa.Column("feedback_reason", sa.Text()),
        sa.UniqueConstraint("assessment_id", "position"),
        sa.CheckConstraint(
            "correct_option_id IN ('A', 'B', 'C', 'D')", name="ck_assessment_option"
        ),
        sa.CheckConstraint(
            "validity IN ('valid', 'pending_review', 'invalid')", name="ck_assessment_validity"
        ),
    )
    op.create_index(
        "ix_assessment_questions_knowledge_point_id", "assessment_questions", ["knowledge_point_id"]
    )
    op.create_table(
        "assessment_submissions",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "assessment_id",
            sa.Uuid(),
            sa.ForeignKey("assessments.id", ondelete="CASCADE"),
            nullable=False,
            unique=True,
        ),
        sa.Column("answers", JSONB(), nullable=False),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "knowledge_mastery",
        sa.Column(
            "knowledge_point_id",
            sa.Uuid(),
            sa.ForeignKey("knowledge_points.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("measured_score", sa.Float()),
        sa.Column("sample_count", sa.Integer(), nullable=False),
        sa.Column("measured_at", sa.DateTime(timezone=True)),
        sa.Column("self_assessment", sa.Float()),
        sa.Column("self_assessed_at", sa.DateTime(timezone=True)),
        sa.Column("revision", sa.Integer(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("knowledge_mastery")
    op.drop_table("assessment_submissions")
    op.drop_table("assessment_questions")
    op.drop_table("assessments")
    op.drop_table("assessment_jobs")
    op.execute("DELETE FROM jobs WHERE kind = 'assessment_generation'")
    op.drop_constraint("ck_jobs_kind_input", "jobs", type_="check")
    op.alter_column("jobs", "material_revision", existing_type=sa.Integer(), nullable=False)
    op.alter_column("jobs", "material_id", existing_type=sa.Uuid(), nullable=False)
    op.drop_column("jobs", "kind")
