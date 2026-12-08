"""Store uploaded material metadata and durable processing jobs."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0007_create_materials_and_jobs"
down_revision = "0006_create_model_consents"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "materials",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column(
            "course_id", sa.Uuid(), sa.ForeignKey("courses.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("file_name", sa.String(2000), nullable=False),
        sa.Column("sha256", sa.LargeBinary(32), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("page_count", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("unparsed_pages", JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True)),
        sa.Column("file_removed_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint("size_bytes BETWEEN 1 AND 20971520", name="ck_materials_size"),
        sa.CheckConstraint("page_count BETWEEN 1 AND 50", name="ck_materials_pages"),
    )
    op.create_index(
        "uq_materials_active_course_sha256",
        "materials",
        ["course_id", "sha256"],
        unique=True,
        postgresql_where=sa.text("deleted_at IS NULL"),
    )
    op.create_table(
        "jobs",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "material_id",
            sa.Uuid(),
            sa.ForeignKey("materials.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("material_revision", sa.Integer(), nullable=False),
        sa.Column(
            "consent_id",
            sa.Uuid(),
            sa.ForeignKey("model_consents.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("attempt", sa.Integer(), nullable=False),
        sa.Column("generation", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("available_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("lease_owner", sa.String(80)),
        sa.Column("lease_expires_at", sa.DateTime(timezone=True)),
        sa.Column("error", JSONB(none_as_null=True)),
        sa.UniqueConstraint("material_id", "material_revision", name="uq_jobs_material_revision"),
    )
    op.create_index("ix_jobs_queue", "jobs", ["status", "available_at", "id"])


def downgrade() -> None:
    op.drop_table("jobs")
    op.drop_table("materials")
