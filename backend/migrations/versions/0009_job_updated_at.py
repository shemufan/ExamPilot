"""Track Job status changes for client polling."""

import sqlalchemy as sa
from alembic import op

revision = "0009_job_updated_at"
down_revision = "0008_material_processing_results"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("jobs", sa.Column("updated_at", sa.DateTime(timezone=True)))
    op.execute("UPDATE jobs SET updated_at = created_at")
    op.alter_column("jobs", "updated_at", nullable=False, server_default=sa.func.clock_timestamp())
    op.execute(
        """
        CREATE FUNCTION set_job_updated_at() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            NEW.updated_at := clock_timestamp();
            RETURN NEW;
        END;
        $$
        """
    )
    op.execute(
        """
        CREATE TRIGGER jobs_set_updated_at
        BEFORE UPDATE OF status, attempt, generation, cancel_requested, error ON jobs
        FOR EACH ROW WHEN (
            (OLD.status, OLD.attempt, OLD.generation, OLD.cancel_requested, OLD.error)
                IS DISTINCT FROM
            (NEW.status, NEW.attempt, NEW.generation, NEW.cancel_requested, NEW.error)
        )
        EXECUTE FUNCTION set_job_updated_at()
        """
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER jobs_set_updated_at ON jobs")
    op.execute("DROP FUNCTION set_job_updated_at()")
    op.drop_column("jobs", "updated_at")
