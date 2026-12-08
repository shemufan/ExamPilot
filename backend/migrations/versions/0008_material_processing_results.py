"""Add durable material processing results, checkpoints and shared AI slots."""

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import Vector
from sqlalchemy.dialects.postgresql import JSONB

revision = "0008_material_processing_results"
down_revision = "0007_create_materials_and_jobs"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "material_pages",
        sa.Column(
            "material_id",
            sa.Uuid(),
            sa.ForeignKey("materials.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("page", sa.Integer(), primary_key=True),
        sa.Column("text", sa.Text(), nullable=False),
    )
    op.create_table(
        "material_chunks",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "material_id",
            sa.Uuid(),
            sa.ForeignKey("materials.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("page", sa.Integer(), nullable=False),
        sa.Column("ordinal", sa.Integer(), nullable=False),
        sa.Column("text", sa.Text()),
        sa.Column("embedding", Vector(384)),
        sa.Column("valid", sa.Boolean(), nullable=False),
    )
    op.create_index("ix_material_chunks_material_id", "material_chunks", ["material_id"])
    op.create_table(
        "knowledge_points",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "course_id", sa.Uuid(), sa.ForeignKey("courses.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("normalized_key", sa.String(64), nullable=False),
        sa.Column("title", sa.String(120), nullable=False),
        sa.Column("chapter", sa.String(120), nullable=False),
        sa.Column("description", sa.String(2000), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.UniqueConstraint("course_id", "normalized_key"),
    )
    op.create_table(
        "knowledge_sources",
        sa.Column(
            "knowledge_point_id",
            sa.Uuid(),
            sa.ForeignKey("knowledge_points.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "chunk_id",
            sa.Uuid(),
            sa.ForeignKey("material_chunks.id", ondelete="CASCADE"),
            primary_key=True,
        ),
    )
    op.create_index("ix_knowledge_sources_chunk_id", "knowledge_sources", ["chunk_id"])
    op.create_table(
        "material_checkpoints",
        sa.Column(
            "job_id", sa.Uuid(), sa.ForeignKey("jobs.id", ondelete="CASCADE"), primary_key=True
        ),
        sa.Column("stage", sa.String(32), primary_key=True),
        sa.Column("input_hash", sa.String(64), primary_key=True),
        sa.Column("generation", sa.Integer(), nullable=False),
        sa.Column("payload", JSONB(), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True)),
    )
    op.create_table(
        "material_staged_embeddings",
        sa.Column(
            "job_id", sa.Uuid(), sa.ForeignKey("jobs.id", ondelete="CASCADE"), primary_key=True
        ),
        sa.Column("chunk_id", sa.Uuid(), primary_key=True),
        sa.Column("vector", Vector(384), nullable=False),
    )
    slots = op.create_table(
        "ai_slots",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=False),
        sa.Column("job_id", sa.Uuid(), sa.ForeignKey("jobs.id", ondelete="SET NULL"), unique=True),
        sa.Column("lease_expires_at", sa.DateTime(timezone=True)),
    )
    op.bulk_insert(slots, [{"id": 1}, {"id": 2}, {"id": 3}])
    op.add_column(
        "jobs",
        sa.Column("cancel_requested", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column(
        "jobs", sa.Column("spent_micros", sa.Integer(), nullable=False, server_default="0")
    )


def downgrade() -> None:
    op.drop_column("jobs", "spent_micros")
    op.drop_column("jobs", "cancel_requested")
    for name in (
        "ai_slots",
        "material_staged_embeddings",
        "material_checkpoints",
        "knowledge_sources",
        "knowledge_points",
        "material_chunks",
        "material_pages",
    ):
        op.drop_table(name)
