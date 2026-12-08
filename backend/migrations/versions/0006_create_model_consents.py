"""Store model consent grants and revocations per account."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0006_create_model_consents"
down_revision = "0005_create_availability"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "model_consents",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("purpose", sa.String(32), nullable=False),
        sa.Column("course_ids", JSONB(), nullable=False),
        sa.Column("data_categories", JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("expires_at > created_at", name="ck_model_consents_expiration"),
    )
    op.create_index(
        "ix_model_consents_user_created_id",
        "model_consents",
        ["user_id", sa.text("created_at DESC"), "id"],
    )


def downgrade() -> None:
    op.drop_table("model_consents")
