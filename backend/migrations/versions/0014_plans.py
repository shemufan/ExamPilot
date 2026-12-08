"""Persist planning jobs, drafts, version snapshots and independent task progress."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0014_plans"
down_revision = "0013_assessments"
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
    _job_check("'assessment_generation', 'plan_generation', 'replan'")
    op.create_table(
        "plan_jobs",
        sa.Column(
            "job_id", sa.Uuid(), sa.ForeignKey("jobs.id", ondelete="CASCADE"), primary_key=True
        ),
        sa.Column(
            "user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("input_revision", sa.Integer(), nullable=False),
        sa.Column("course_ids", JSONB(), nullable=False),
        sa.Column("base_version_id", sa.Uuid()),
        sa.Column("snapshot", JSONB(), nullable=False),
        sa.Column("allowed_new_point_ids", JSONB(), nullable=False),
    )
    op.create_index("ix_plan_jobs_user_id", "plan_jobs", ["user_id"])
    op.create_table(
        "plan_drafts",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("job_id", sa.Uuid(), sa.ForeignKey("jobs.id", ondelete="SET NULL"), unique=True),
        sa.Column("base_version_id", sa.Uuid()),
        sa.Column("course_ids", JSONB(), nullable=False),
        sa.Column("input_revision", sa.Integer(), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("mode", sa.String(20), nullable=False),
        sa.Column("status", sa.String(12), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("schedule_input", JSONB(), nullable=False),
        sa.Column("schedule_result", JSONB(), nullable=False),
        sa.Column("source_refs", JSONB(), nullable=False),
        sa.CheckConstraint("revision >= 1", name="ck_plan_draft_revision"),
        sa.CheckConstraint(
            "mode IN ('initial', 'replan', 'manual_adjustment')", name="ck_plan_draft_mode"
        ),
        sa.CheckConstraint(
            "status IN ('draft', 'confirmed', 'rejected')", name="ck_plan_draft_status"
        ),
    )
    op.create_index("ix_plan_draft_user_created", "plan_drafts", ["user_id", "created_at", "id"])
    op.create_table(
        "plan_versions",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column(
            "draft_id",
            sa.Uuid(),
            sa.ForeignKey("plan_drafts.id", ondelete="CASCADE"),
            nullable=False,
            unique=True,
        ),
        sa.Column("base_version_id", sa.Uuid()),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(12), nullable=False),
        sa.Column("course_ids", JSONB(), nullable=False),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("tasks", JSONB(), nullable=False),
        sa.UniqueConstraint("user_id", "version_number"),
        sa.CheckConstraint("status IN ('active', 'superseded')", name="ck_plan_version_status"),
    )
    op.create_index(
        "uq_plan_active_user",
        "plan_versions",
        ["user_id"],
        unique=True,
        postgresql_where=sa.text("status = 'active'"),
    )
    op.create_table(
        "plan_task_progress",
        sa.Column(
            "user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
        ),
        sa.Column("task_key", sa.String(80), primary_key=True),
        sa.Column("status", sa.String(12), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("remaining_minutes", sa.Integer(), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint("revision >= 1", name="ck_plan_progress_revision"),
        sa.CheckConstraint(
            "(status = 'completed' AND remaining_minutes = 0 AND completed_at IS NOT NULL) OR "
            "(status IN ('not_started', 'in_progress') AND remaining_minutes BETWEEN 1 AND 1440 "
            "AND completed_at IS NULL)",
            name="ck_plan_progress_state",
        ),
    )


def downgrade() -> None:
    op.drop_table("plan_task_progress")
    op.drop_table("plan_versions")
    op.drop_table("plan_drafts")
    op.drop_table("plan_jobs")
    op.execute("DELETE FROM jobs WHERE kind IN ('plan_generation', 'replan')")
    _job_check("'assessment_generation'")
