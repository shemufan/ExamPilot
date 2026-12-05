import asyncio
import os

import pytest
from sqlalchemy import text

from app.bootstrap import build_runtime
from app.config import Settings
from app.infrastructure.db.session import configure_event_loop

pytestmark = pytest.mark.integration


def test_postgres_migration_and_vector_distance():
    database_url = os.getenv("TEST_DATABASE_URL")
    if not database_url:
        pytest.skip("Set TEST_DATABASE_URL to an isolated, migrated PostgreSQL database")
    configure_event_loop()

    async def exercise():
        runtime = build_runtime(Settings(database_url=database_url))
        try:
            await runtime.health.check_database()
            async with runtime.engine.connect() as connection:
                version = await connection.scalar(text("SELECT version_num FROM alembic_version"))
                assert version == "0001_enable_pgvector"
                distance = await connection.scalar(
                    text("SELECT '[1,0,0]'::vector <=> '[1,0,0]'::vector")
                )
                assert distance == 0
        finally:
            await runtime.close()

    asyncio.run(exercise())
