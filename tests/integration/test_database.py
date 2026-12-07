import asyncio
import os
from pathlib import Path
from uuid import uuid4

import httpx
import pytest
from alembic.config import Config
from alembic.script import ScriptDirectory
from argon2 import PasswordHasher
from sqlalchemy import text

from app.bootstrap import build_runtime
from app.config import Settings
from app.entrypoints.api.main import create_app
from app.infrastructure.db.session import configure_event_loop

pytestmark = pytest.mark.integration
BACKEND = Path(__file__).resolve().parents[2] / "backend"


@pytest.fixture
def database_url():
    database_url = os.getenv("TEST_DATABASE_URL")
    if not database_url:
        pytest.skip("Set TEST_DATABASE_URL to an isolated, migrated PostgreSQL database")
    return database_url


def test_postgres_migration_and_vector_distance(database_url):
    configure_event_loop()
    migrations = ScriptDirectory.from_config(Config(str(BACKEND / "alembic.ini")))

    async def exercise():
        runtime = build_runtime(Settings(database_url=database_url))
        try:
            await runtime.health.check_database()
            async with runtime.engine.connect() as connection:
                version = await connection.scalar(text("SELECT version_num FROM alembic_version"))
                assert version == migrations.get_current_head()
                distance = await connection.scalar(
                    text("SELECT '[1,0,0]'::vector <=> '[1,0,0]'::vector")
                )
                assert distance == 0
        finally:
            await runtime.close()

    asyncio.run(exercise())


def test_concurrent_registration_stores_one_account(database_url):
    configure_event_loop()
    username = f"test_{uuid4().hex[:20]}"
    password = "IntegrationPass123!"
    payload = {
        "username": username,
        "nickname": "测试学生",
        "password": password,
        "confirmPassword": password,
    }
    origin = "http://testserver"
    app = create_app(Settings(database_url=database_url))

    async def exercise():
        async with app.router.lifespan_context(app):
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url=origin,
                headers={"Origin": origin},
            ) as client:
                responses = await asyncio.gather(
                    client.post("/api/users", json=payload),
                    client.post("/api/users", json={**payload, "username": username.upper()}),
                )
            success, conflict = sorted(responses, key=lambda response: response.status_code)
            assert (success.status_code, conflict.status_code) == (201, 409)
            assert conflict.json()["error"]["code"] == "USERNAME_TAKEN"

            async with app.state.runtime.engine.begin() as connection:
                result = await connection.execute(
                    text(
                        "SELECT id, password_hash, revision, input_revision "
                        "FROM users WHERE username = :username"
                    ),
                    {"username": username},
                )
                account = result.one()
                await connection.execute(
                    text("DELETE FROM users WHERE id = :id"), {"id": account.id}
                )
            assert str(account.id) == success.json()["id"]
            assert account.revision == account.input_revision == 1
            assert account.password_hash.startswith("$argon2id$")
            assert PasswordHasher().verify(account.password_hash, password)

    asyncio.run(exercise())
