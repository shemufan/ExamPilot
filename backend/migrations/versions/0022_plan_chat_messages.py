"""Add per-plan conversational chat history table."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0022_plan_chat_messages"
down_revision = "0021_plan_naming_and_chat"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "plan_chat_messages",
        sa.Column("id", sa.Uuid(as_uuid=False), primary_key=True),
        sa.Column(
            "user_id",
            sa.Uuid(as_uuid=False),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("thread_key", sa.String(length=80), nullable=False),
        sa.Column(
            "plan_version_id",
            sa.Uuid(as_uuid=False),
            sa.ForeignKey("plan_versions.id", ondelete="CASCADE"),
            nullable=True,
        ),
        sa.Column("client_turn_id", sa.String(length=80), nullable=False),
        sa.Column("role", sa.String(length=12), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column(
            "meta",
            JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("role IN ('user', 'assistant')", name="ck_plan_chat_message_role"),
        sa.CheckConstraint("seq >= 1", name="ck_plan_chat_message_seq"),
        sa.UniqueConstraint(
            "user_id",
            "thread_key",
            "client_turn_id",
            name="uq_plan_chat_user_thread_turn",
        ),
    )
    op.create_index(
        "ix_plan_chat_user_thread_seq",
        "plan_chat_messages",
        ["user_id", "thread_key", "seq"],
    )
    op.create_index(
        "ix_plan_chat_plan_version",
        "plan_chat_messages",
        ["plan_version_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_plan_chat_plan_version", table_name="plan_chat_messages")
    op.drop_index("ix_plan_chat_user_thread_seq", table_name="plan_chat_messages")
    op.drop_table("plan_chat_messages")
