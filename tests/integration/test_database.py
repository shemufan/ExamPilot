import asyncio
import os
from contextlib import asynccontextmanager
from datetime import timedelta
from hashlib import sha256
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
_ACCOUNT_ORIGIN = "https://accounts.example"
_ACCOUNT_PASSWORD = " IntegrationPass123! "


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


def test_login_persists_hashed_sessions_and_expiration(database_url):
    username = f"login{uuid4().hex[:20]}"
    password = " IntegrationPass123! "
    payload = {"username": username, "password": password, "nickname": "测试学生"}
    origin = "https://exampilot.example"
    app = create_app(Settings(app_env="test", database_url=database_url))

    async def exercise():
        async with app.router.lifespan_context(app):
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url=origin,
                headers={"Origin": origin},
            ) as client:
                registered = await client.post(
                    "/api/users", json={**payload, "confirmPassword": password}
                )
                assert registered.status_code == 201
                login = {"username": username.upper(), "password": password}
                logins = [await client.post("/api/sessions", json=login) for _ in range(2)]
            expected_tokens = {}
            for response in logins:
                assert response.status_code == 200
                assert response.json()["user"] == registered.json()
                session_digest = sha256(response.cookies["ep_session"].encode("ascii")).digest()
                expected_tokens[session_digest] = response.json()["csrfToken"]

            async with app.state.runtime.engine.begin() as connection:
                result = await connection.execute(
                    text(
                        "SELECT token_hash, csrf_token, created_at, "
                        "idle_expires_at, absolute_expires_at "
                        "FROM sessions JOIN users ON users.id = sessions.user_id "
                        "WHERE users.username = :username"
                    ),
                    {"username": username},
                )
                sessions = result.all()
                await connection.execute(
                    text("DELETE FROM users WHERE username = :username"), {"username": username}
                )
            assert len(sessions) == len(expected_tokens) == 2
            for session in sessions:
                assert expected_tokens[session.token_hash] == session.csrf_token
                assert session.idle_expires_at - session.created_at == timedelta(minutes=30)
                assert session.absolute_expires_at - session.created_at == timedelta(hours=24)

    asyncio.run(exercise())


@pytest.mark.parametrize("shared_key", ["username", "client_ip"])
def test_login_limits_concurrent_failures_by_account_and_ip(database_url, shared_key):
    nonce = uuid4().hex
    username_prefix = f"limit{nonce[:20]}"
    ip_prefix = f"2001:db8:{nonce[20:24]}:{nonce[24:28]}::"
    origin = "https://exampilot.example"
    app = create_app(Settings(app_env="test", database_url=database_url))

    async def attempt(index):
        username_suffix = 0 if shared_key == "username" else index
        ip_suffix = 1 if shared_key == "client_ip" else index + 1
        transport = httpx.ASGITransport(app=app, client=(f"{ip_prefix}{ip_suffix:x}", 50123))
        async with httpx.AsyncClient(transport=transport, base_url=origin) as client:
            return await client.post(
                "/api/sessions",
                json={
                    "username": f"{username_prefix}{username_suffix}",
                    "password": "WrongPass123!",
                },
                headers={"Origin": origin},
            )

    async def exercise():
        async with app.router.lifespan_context(app):
            responses = await asyncio.gather(*(attempt(index) for index in range(12)))
            assert sorted(response.status_code for response in responses) == [401] * 10 + [429] * 2
            for response in responses:
                assert "Set-Cookie" not in response.headers
                if response.status_code == 429:
                    assert response.json()["error"]["code"] == "RATE_LIMITED"
                    assert 1 <= int(response.headers["Retry-After"]) <= 60

            match = {"username": f"{username_prefix}%"}
            async with app.state.runtime.engine.begin() as connection:
                result = await connection.execute(
                    text("SELECT id FROM login_failures WHERE username LIKE :username ORDER BY id"),
                    match,
                )
                failure_ids = result.scalars().all()
                assert len(failure_ids) == 10
                await connection.execute(
                    text(
                        "UPDATE login_failures SET failed_at = now() - interval '61 seconds' "
                        "WHERE id = :id"
                    ),
                    {"id": failure_ids[0]},
                )

            assert (await attempt(12)).status_code == 401
            assert (await attempt(13)).status_code == 429
            async with app.state.runtime.engine.begin() as connection:
                result = await connection.execute(
                    text("DELETE FROM login_failures WHERE username LIKE :username RETURNING id"),
                    match,
                )
                remaining_failures = result.scalars().all()
            assert len(remaining_failures) == 10
            assert failure_ids[0] not in remaining_failures

    asyncio.run(exercise())


@asynccontextmanager
async def _account_client(app):
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url=_ACCOUNT_ORIGIN,
        headers={"Origin": _ACCOUNT_ORIGIN},
    ) as client:
        yield client


async def _register_account(client, username):
    response = await client.post(
        "/api/users",
        json={
            "username": username,
            "nickname": "测试学生",
            "password": _ACCOUNT_PASSWORD,
            "confirmPassword": _ACCOUNT_PASSWORD,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


async def _login_account(client, username, password=_ACCOUNT_PASSWORD):
    response = await client.post("/api/sessions", json={"username": username, "password": password})
    assert response.status_code == 200, response.text
    return response.json()


async def _delete_test_account(app, username):
    async with app.state.runtime.engine.begin() as connection:
        await connection.execute(
            text("DELETE FROM users WHERE username = :username"), {"username": username}
        )


def test_logout_revokes_only_the_current_session(database_url):
    username = f"logout{uuid4().hex[:20]}"
    app = create_app(Settings(app_env="test", database_url=database_url))

    async def exercise():
        async with app.router.lifespan_context(app), _account_client(app) as first:
            await _register_account(first, username)
            try:
                async with _account_client(app) as second:
                    first_login = await _login_account(first, username)
                    second_login = await _login_account(second, username)
                    first_token = first.cookies["ep_session"]
                    invalid = await first.delete(
                        "/api/sessions/current", headers={"X-CSRF-Token": second_login["csrfToken"]}
                    )
                    assert invalid.status_code == 403
                    assert invalid.json()["error"]["code"] == "CSRF_INVALID"

                    first_headers = {
                        "Cookie": f"ep_session={first_token}",
                        "X-CSRF-Token": first_login["csrfToken"],
                    }
                    responses = await asyncio.gather(
                        first.delete("/api/sessions/current", headers=first_headers),
                        first.delete("/api/sessions/current", headers=first_headers),
                    )
                    success, revoked = sorted(responses, key=lambda response: response.status_code)
                    assert (success.status_code, revoked.status_code) == (204, 401)
                    assert revoked.json()["error"]["code"] == "UNAUTHENTICATED"
                    assert success.content == b""
                    assert "Max-Age=0" in success.headers["Set-Cookie"]

                    other_device = await second.delete(
                        "/api/sessions/current", headers={"X-CSRF-Token": second_login["csrfToken"]}
                    )
                    assert other_device.status_code == 204
            finally:
                await _delete_test_account(app, username)

    asyncio.run(exercise())
