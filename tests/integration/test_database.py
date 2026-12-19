import asyncio
import os
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from pathlib import Path
from uuid import UUID, uuid4, uuid5

import httpx
import pymupdf
import pytest
from alembic.config import Config
from alembic.script import ScriptDirectory
from argon2 import PasswordHasher
from pydantic import SecretStr
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.errors import ContractError
from app.application.ports import ToolError
from app.application.schemas.agent import KnowledgeOutput
from app.application.schemas.agent.knowledge import KnowledgeCandidate
from app.application.schemas.internal import ModelResponse, ModelUsage
from app.application.services.accounts_courses.login import LoginService
from app.application.tool_gateway.materials import MaterialReadTools
from app.bootstrap import build_runtime
from app.config import Settings
from app.domain.delete_previews import DeleteImpact, DeletePreviewSigner
from app.entrypoints.api.dependencies import get_login_service
from app.entrypoints.api.main import create_app
from app.entrypoints.worker.materials import execute_material_job
from app.infrastructure.db.models.availability import AvailabilityRow
from app.infrastructure.db.repositories.assessment_processing import (
    require_assessment_consent,
)
from app.infrastructure.db.repositories.course_questions import (
    require_course_question_consent,
)
from app.infrastructure.db.repositories.material_jobs import PostgresMaterialJobs
from app.infrastructure.db.repositories.material_processing import (
    PostgresMaterialProcessing,
)
from app.infrastructure.db.repositories.materials import require_material_consent
from app.infrastructure.db.repositories.plan_data import require_plan_consent
from app.infrastructure.db.session import configure_event_loop

pytestmark = pytest.mark.integration
BACKEND = Path(__file__).resolve().parents[2] / "backend"
_ACCOUNT_ORIGIN = "https://accounts.example"
_ACCOUNT_PASSWORD = " IntegrationPass123! "
_NEW_ACCOUNT_PASSWORD = " RevisedPass456! "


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


def test_availability_read_loads_only_the_session_users_settings(database_url):
    usernames = [f"availability{uuid4().hex[:18]}" for _ in range(2)]
    app = create_app(Settings(app_env="test", database_url=database_url))

    async def exercise():
        async with (
            app.router.lifespan_context(app),
            _account_client(app) as owner,
            _account_client(app) as other,
        ):
            try:
                user = await _register_account(owner, usernames[0])
                other_user = await _register_account(other, usernames[1])
                await _login_account(owner, usernames[0])
                await _login_account(other, usernames[1])

                initial = await owner.get("/api/availability")
                assert initial.status_code == 200
                assert initial.json()["revision"] == 0

                weekly = [{"weekday": 1, "start": "19:00", "end": "21:00"}]
                overrides = [
                    {
                        "date": "2026-12-12",
                        "slots": [{"start": "09:00", "end": "10:00"}],
                        "dailyLimitMinutes": None,
                    }
                ]
                async with app.state.runtime.engine.begin() as connection:
                    await connection.execute(
                        AvailabilityRow.__table__.insert().values(
                            user_id=user["id"],
                            revision=4,
                            timezone="Asia/Tokyo",
                            planning_start_at=datetime.fromisoformat("2026-12-06T19:00:00+09:00"),
                            daily_limit_minutes=120,
                            weekly_slots=weekly,
                            date_overrides=overrides,
                        )
                    )

                saved = await owner.get("/api/availability")
                assert saved.status_code == 200, saved.text
                assert saved.json() == {
                    "revision": 4,
                    "timezone": "Asia/Tokyo",
                    "planningStartAt": "2026-12-06T10:00:00Z",
                    "dailyLimitMinutes": 120,
                    "weeklySlots": weekly,
                    "dateOverrides": overrides,
                }
                unconfigured = await other.get("/api/availability")
                assert unconfigured.status_code == 200
                assert unconfigured.json() == initial.json()

                token_hash = sha256(owner.cookies["ep_session"].encode("ascii")).digest()
                async with app.state.runtime.engine.begin() as connection:
                    assert (
                        await connection.scalar(
                            text("SELECT revision FROM user_availability WHERE user_id = :id"),
                            {"id": other_user["id"]},
                        )
                        is None
                    )
                    await connection.execute(
                        text(
                            "UPDATE sessions SET idle_expires_at = now() WHERE token_hash = :hash"
                        ),
                        {"hash": token_hash},
                    )

                expired = await owner.get("/api/availability")
                assert expired.status_code == 401
                assert expired.json()["error"]["code"] == "UNAUTHENTICATED"
            finally:
                for username in usernames:
                    await _delete_test_account(app, username)

    asyncio.run(exercise())


def test_availability_write_replaces_the_configuration_and_updates_revisions(database_url):
    username = f"availability{uuid4().hex[:18]}"
    app = create_app(Settings(app_env="test", database_url=database_url))
    weekly = [
        {"weekday": 3, "start": "18:00", "end": "20:00"},
        {"weekday": 1, "start": "18:00", "end": "20:00"},
    ]
    override = {"date": "2026-12-12", "slots": []}
    payload = {
        "revision": 0,
        "timezone": "Asia/Shanghai",
        "planningStartAt": "2025-12-06T19:00:00+08:00",
        "dailyLimitMinutes": 1440,
        "weeklySlots": weekly,
        "dateOverrides": [override],
    }

    async def exercise():
        async with app.router.lifespan_context(app), _account_client(app) as client:
            user = await _register_account(client, username)
            try:
                login = await _login_account(client, username)
                csrf = {"X-CSRF-Token": login["csrfToken"]}
                forbidden = await client.put("/api/availability", json=payload)
                assert forbidden.status_code == 403
                assert forbidden.json()["error"]["code"] == "CSRF_INVALID"

                created = await client.put("/api/availability", json=payload, headers=csrf)
                assert created.status_code == 200, created.text
                saved = created.json()["availability"]
                assert saved == {
                    **payload,
                    "revision": 1,
                    "planningStartAt": "2025-12-06T11:00:00Z",
                    "weeklySlots": list(reversed(weekly)),
                    "dateOverrides": [{**override, "dailyLimitMinutes": None}],
                }
                assert created.json()["inputRevision"] == 2
                assert (await client.get("/api/availability")).json() == saved

                unchanged = await client.put(
                    "/api/availability",
                    json={**payload, "revision": 1, "planningStartAt": saved["planningStartAt"]},
                    headers=csrf,
                )
                assert unchanged.status_code == 200
                assert unchanged.json() == created.json()

                replacement = {
                    **saved,
                    "dailyLimitMinutes": 0,
                    "weeklySlots": [],
                    "dateOverrides": [],
                }
                updated = await client.put("/api/availability", json=replacement, headers=csrf)
                assert updated.status_code == 200, updated.text
                assert updated.json()["availability"] == {**replacement, "revision": 2}
                assert updated.json()["inputRevision"] == 3
                assert (await client.get("/api/availability")).json() == updated.json()[
                    "availability"
                ]

                stale = await client.put("/api/availability", json=replacement, headers=csrf)
                assert stale.status_code == 409
                assert stale.json()["error"]["code"] == "VERSION_CONFLICT"
                assert stale.json()["error"]["details"] == {
                    "expectedRevision": 1,
                    "currentRevision": 2,
                }
                async with app.state.runtime.engine.connect() as connection:
                    assert (
                        await connection.scalar(
                            text("SELECT input_revision FROM users WHERE id = :id"),
                            {"id": user["id"]},
                        )
                        == 3
                    )
            finally:
                await _delete_test_account(app, username)

    asyncio.run(exercise())


def test_availability_write_serializes_concurrent_first_saves(database_url):
    username = f"availability{uuid4().hex[:18]}"
    app = create_app(Settings(app_env="test", database_url=database_url))
    payload = {
        "revision": 0,
        "timezone": "Asia/Shanghai",
        "planningStartAt": "2026-12-06T19:00:00+08:00",
        "dailyLimitMinutes": 60,
        "weeklySlots": [],
        "dateOverrides": [],
    }

    async def exercise():
        async with (
            app.router.lifespan_context(app),
            _account_client(app) as first,
            _account_client(app) as second,
        ):
            await _register_account(first, username)
            try:
                first_login = await _login_account(first, username)
                second_login = await _login_account(second, username)
                responses = await asyncio.gather(
                    first.put(
                        "/api/availability",
                        json=payload,
                        headers={"X-CSRF-Token": first_login["csrfToken"]},
                    ),
                    second.put(
                        "/api/availability",
                        json={**payload, "dailyLimitMinutes": 120},
                        headers={"X-CSRF-Token": second_login["csrfToken"]},
                    ),
                )
                success, stale = sorted(responses, key=lambda response: response.status_code)
                assert (success.status_code, stale.status_code) == (200, 409)
                assert stale.json()["error"]["details"] == {
                    "expectedRevision": 0,
                    "currentRevision": 1,
                }
                assert success.json()["inputRevision"] == 2
                assert (await second.get("/api/availability")).json() == success.json()[
                    "availability"
                ]
            finally:
                await _delete_test_account(app, username)

    asyncio.run(exercise())


def test_course_listing_returns_only_active_courses_in_exam_order(database_url):
    usernames = [f"list{uuid4().hex[:20]}" for _ in range(2)]
    app = create_app(Settings(app_env="test", database_url=database_url))

    async def create_course(client, csrf_token, name, exam_at):
        response = await client.post(
            "/api/courses",
            json={"name": name, "examAt": exam_at, "idempotencyKey": name},
            headers={"X-CSRF-Token": csrf_token},
        )
        assert response.status_code == 201, response.text
        return response.json()

    async def exercise():
        async with (
            app.router.lifespan_context(app),
            _account_client(app) as first,
            _account_client(app) as other,
        ):
            try:
                await _register_account(first, usernames[0])
                await _register_account(other, usernames[1])
                first_csrf = (await _login_account(first, usernames[0]))["csrfToken"]
                other_csrf = (await _login_account(other, usernames[1]))["csrfToken"]

                empty = await first.get("/api/courses")
                assert empty.status_code == 200
                assert empty.json() == {"items": [], "total": 0}

                undated = await create_course(first, first_csrf, "未定时间", None)
                later = await create_course(
                    first, first_csrf, "较晚考试", "2026-12-22T09:00:00+08:00"
                )
                early = await create_course(
                    first, first_csrf, "较早考试", "2026-12-19T09:00:00+08:00"
                )
                tied = await create_course(
                    first, first_csrf, "考试同一时间", "2026-12-19T01:00:00Z"
                )
                deleted = await create_course(first, first_csrf, "已删除", "2026-12-15T09:00:00Z")
                other_course = await create_course(other, other_csrf, "其他账号的课程", None)

                token_hash = sha256(first.cookies["ep_session"].encode("ascii")).digest()
                async with app.state.runtime.engine.begin() as connection:
                    await connection.execute(
                        text("UPDATE courses SET deleted_at = clock_timestamp() WHERE id = :id"),
                        {"id": deleted["id"]},
                    )
                    short_expiry = await connection.scalar(
                        text(
                            "UPDATE sessions SET idle_expires_at = now() + interval '2 minutes' "
                            "WHERE token_hash = :hash RETURNING idle_expires_at"
                        ),
                        {"hash": token_hash},
                    )

                listing = await first.get("/api/courses")
                assert listing.status_code == 200
                tied_courses = sorted([early, tied], key=lambda course: course["id"])
                assert listing.json() == {"items": [*tied_courses, later, undated], "total": 4}

                other_listing = await other.get("/api/courses")
                assert other_listing.status_code == 200
                assert other_listing.json() == {"items": [other_course], "total": 1}
                async with app.state.runtime.engine.begin() as connection:
                    refreshed = await connection.scalar(
                        text("SELECT idle_expires_at FROM sessions WHERE token_hash = :hash"),
                        {"hash": token_hash},
                    )
                    assert refreshed > short_expiry
                    await connection.execute(
                        text(
                            "UPDATE sessions SET idle_expires_at = now() WHERE token_hash = :hash"
                        ),
                        {"hash": token_hash},
                    )

                expired = await first.get("/api/courses")
                assert expired.status_code == 401
                assert expired.json()["error"]["code"] == "UNAUTHENTICATED"
            finally:
                for username in usernames:
                    await _delete_test_account(app, username)

    asyncio.run(exercise())


def test_course_detail_only_returns_active_courses_owned_by_the_session(database_url):
    usernames = [f"detail{uuid4().hex[:20]}" for _ in range(2)]
    app = create_app(Settings(app_env="test", database_url=database_url))

    async def exercise():
        async with (
            app.router.lifespan_context(app),
            _account_client(app) as owner,
            _account_client(app) as other,
        ):
            try:
                await _register_account(owner, usernames[0])
                await _register_account(other, usernames[1])
                owner_login = await _login_account(owner, usernames[0])
                await _login_account(other, usernames[1])
                created = await owner.post(
                    "/api/courses",
                    json={
                        "name": "数据结构",
                        "examAt": "2026-12-19T09:00:00+08:00",
                        "idempotencyKey": "detail",
                    },
                    headers={"X-CSRF-Token": owner_login["csrfToken"]},
                )
                assert created.status_code == 201, created.text
                course = created.json()
                path = f"/api/courses/{course['id']}"

                detail = await owner.get(path)
                assert detail.status_code == 200
                assert detail.json() == course
                private = await other.get(path)
                missing = await owner.get(f"/api/courses/{uuid4()}")
                short_id = await owner.get("/api/courses/course_01")

                async with app.state.runtime.engine.begin() as connection:
                    await connection.execute(
                        text("UPDATE courses SET deleted_at = clock_timestamp() WHERE id = :id"),
                        {"id": course["id"]},
                    )
                deleted = await owner.get(path)

                responses = (private, missing, short_id, deleted)
                assert all(response.status_code == 404 for response in responses)
                errors = [response.json()["error"] for response in responses]
                for response, error in zip(responses, errors, strict=True):
                    assert error.pop("requestId") == response.headers["X-Request-Id"]
                    assert error["code"] == "NOT_FOUND"
                    assert error["details"] == {}
                assert all(error == errors[0] for error in errors[1:])
            finally:
                for username in usernames:
                    await _delete_test_account(app, username)

    asyncio.run(exercise())


def test_course_update_preserves_omitted_fields_and_versions(database_url):
    username = f"edit{uuid4().hex[:20]}"
    app = create_app(Settings(app_env="test", database_url=database_url))

    async def exercise():
        async with app.router.lifespan_context(app), _account_client(app) as client:
            await _register_account(client, username)
            try:
                login = await _login_account(client, username)
                headers = {"X-CSRF-Token": login["csrfToken"]}
                created = await client.post(
                    "/api/courses",
                    json={
                        "name": "数据结构",
                        "description": "期末复习",
                        "examAt": "2026-12-19T09:00:00+08:00",
                        "idempotencyKey": "edit",
                    },
                    headers=headers,
                )
                assert created.status_code == 201, created.text
                course = created.json()
                path = f"/api/courses/{course['id']}"

                renamed = await client.patch(
                    path, json={"revision": 1, "name": " 数据结构 II "}, headers=headers
                )
                assert renamed.status_code == 200, renamed.text
                assert renamed.json()["course"] == {**course, "name": "数据结构 II", "revision": 2}
                assert renamed.json()["inputRevision"] == 2

                unchanged = await client.patch(
                    path,
                    json={"revision": 2, "name": "数据结构 II", "examAt": "2026-12-19T01:00:00Z"},
                    headers=headers,
                )
                assert unchanged.status_code == 200, unchanged.text
                assert unchanged.json() == renamed.json()

                cleared = await client.patch(
                    path, json={"revision": 2, "examAt": None, "priority": 4}, headers=headers
                )
                assert cleared.status_code == 200, cleared.text
                assert cleared.json() == {
                    "course": {
                        **renamed.json()["course"],
                        "examAt": None,
                        "priority": 4,
                        "revision": 3,
                    },
                    "inputRevision": 3,
                    "planImpact": {"reviewSuggested": False, "affectedTaskKeys": [], "reasons": []},
                }

                empty_scope = await client.patch(
                    path, json={"revision": 3, "includedKnowledgePointIds": []}, headers=headers
                )
                assert empty_scope.status_code == 200, empty_scope.text
                assert empty_scope.json() == cleared.json()

                invalid_scope = await client.patch(
                    path,
                    json={
                        "revision": 3,
                        "description": "不可保存",
                        "includedKnowledgePointIds": [str(uuid4())],
                    },
                    headers=headers,
                )
                assert invalid_scope.status_code == 422
                assert invalid_scope.json()["error"]["code"] == "INVALID_INPUT"
                assert invalid_scope.json()["error"]["details"] == {
                    "field": "includedKnowledgePointIds"
                }
                fetched = await client.get(path)
                assert fetched.status_code == 200
                assert fetched.json() == cleared.json()["course"]
            finally:
                await _delete_test_account(app, username)

    asyncio.run(exercise())


def test_course_update_serializes_versions_and_checks_course_ownership(database_url):
    usernames = [f"edit{uuid4().hex[:20]}" for _ in range(2)]
    app = create_app(Settings(app_env="test", database_url=database_url))

    async def exercise():
        async with (
            app.router.lifespan_context(app),
            _account_client(app) as owner,
            _account_client(app) as second,
            _account_client(app) as other,
        ):
            try:
                await _register_account(owner, usernames[0])
                await _register_account(other, usernames[1])
                owner_headers = {
                    "X-CSRF-Token": (await _login_account(owner, usernames[0]))["csrfToken"]
                }
                second_headers = {
                    "X-CSRF-Token": (await _login_account(second, usernames[0]))["csrfToken"]
                }
                other_headers = {
                    "X-CSRF-Token": (await _login_account(other, usernames[1]))["csrfToken"]
                }
                created = await owner.post(
                    "/api/courses",
                    json={"name": "线性代数", "examAt": None, "idempotencyKey": "race"},
                    headers=owner_headers,
                )
                assert created.status_code == 201, created.text
                path = f"/api/courses/{created.json()['id']}"

                private = await other.patch(
                    path, json={"revision": 1, "priority": 5}, headers=other_headers
                )
                invalid = await owner.patch(
                    path, json={"revision": 1, "priority": 5}, headers=other_headers
                )
                assert private.status_code == 404
                assert private.json()["error"]["code"] == "NOT_FOUND"
                assert invalid.status_code == 403
                assert invalid.json()["error"]["code"] == "CSRF_INVALID"

                responses = await asyncio.gather(
                    owner.patch(path, json={"revision": 1, "priority": 4}, headers=owner_headers),
                    second.patch(path, json={"revision": 1, "priority": 5}, headers=second_headers),
                )
                success, conflict = sorted(responses, key=lambda response: response.status_code)
                assert (success.status_code, conflict.status_code) == (200, 409)
                assert conflict.json()["error"]["code"] == "VERSION_CONFLICT"
                assert conflict.json()["error"]["details"] == {
                    "expectedRevision": 1,
                    "currentRevision": 2,
                }
                expected_priority = 4 if success is responses[0] else 5
                assert success.json()["course"]["priority"] == expected_priority
                assert success.json()["inputRevision"] == 3
                fetched = await owner.get(path)
                assert fetched.status_code == 200
                assert fetched.json() == success.json()["course"]
            finally:
                for username in usernames:
                    await _delete_test_account(app, username)

    asyncio.run(exercise())


def test_course_delete_preview_does_not_change_the_course_and_is_owner_only(database_url):
    usernames = [f"preview{uuid4().hex[:20]}" for _ in range(2)]
    signing_key = "test-only-shared-course-preview-signing-key"
    app = create_app(
        Settings(
            app_env="production",
            database_url=database_url,
            delete_preview_signing_key=SecretStr(signing_key),
        )
    )

    async def exercise():
        async with (
            app.router.lifespan_context(app),
            _account_client(app) as owner,
            _account_client(app) as other,
        ):
            try:
                user = await _register_account(owner, usernames[0])
                await _register_account(other, usernames[1])
                login = await _login_account(owner, usernames[0])
                await _login_account(other, usernames[1])
                created = await owner.post(
                    "/api/courses",
                    json={"name": "数据结构", "examAt": None, "idempotencyKey": "preview"},
                    headers={"X-CSRF-Token": login["csrfToken"]},
                )
                assert created.status_code == 201, created.text
                course = created.json()
                path = f"/api/courses/{course['id']}"
                preview = await owner.get(f"{path}/delete-preview")
                assert preview.status_code == 200, preview.text
                body = preview.json()
                assert body["resourceId"] == course["id"]
                assert body["counts"] == {
                    "materials": 0,
                    "knowledgePoints": 0,
                    "assessments": 0,
                    "submissions": 0,
                    "affectedTasks": 0,
                }
                assert body["affectedTaskKeys"] == []
                signer = DeletePreviewSigner(signing_key.encode("utf-8"))
                claims = signer.verify(body["deleteToken"], datetime.now(UTC))
                assert claims is not None
                assert (
                    claims.user_id,
                    claims.resource_id,
                    claims.revision,
                    claims.impact_hash,
                ) == (user["id"], course["id"], course["revision"], DeleteImpact().fingerprint())

                private = await other.get(f"{path}/delete-preview")
                missing = await other.get(f"/api/courses/{uuid4()}/delete-preview")
                assert private.status_code == missing.status_code == 404
                assert (
                    private.json()["error"]["code"]
                    == missing.json()["error"]["code"]
                    == "NOT_FOUND"
                )
                assert (await owner.get(path)).json() == course
                async with app.state.runtime.engine.connect() as connection:
                    assert (
                        await connection.scalar(
                            text("SELECT input_revision FROM users WHERE id = :id"),
                            {"id": user["id"]},
                        )
                        == 2
                    )
            finally:
                for username in usernames:
                    await _delete_test_account(app, username)

    asyncio.run(exercise())


def test_course_delete_replays_the_same_result_and_hides_the_deleted_course(database_url):
    usernames = [f"delete{uuid4().hex[:20]}" for _ in range(2)]
    app = create_app(Settings(app_env="test", database_url=database_url))

    async def exercise():
        async with (
            app.router.lifespan_context(app),
            _account_client(app) as owner,
            _account_client(app) as other,
        ):
            try:
                user = await _register_account(owner, usernames[0])
                await _register_account(other, usernames[1])
                owner_login = await _login_account(owner, usernames[0])
                other_login = await _login_account(other, usernames[1])
                created = await owner.post(
                    "/api/courses",
                    json={"name": "数据结构", "examAt": None, "idempotencyKey": "new_course"},
                    headers={"X-CSRF-Token": owner_login["csrfToken"]},
                )
                assert created.status_code == 201, created.text
                course = created.json()
                path = f"/api/courses/{course['id']}"
                preview = await owner.get(f"{path}/delete-preview")
                assert preview.status_code == 200
                headers = {
                    "X-CSRF-Token": owner_login["csrfToken"],
                    "X-Delete-Token": preview.json()["deleteToken"],
                    "Idempotency-Key": "delete_once",
                }
                wrong_csrf = {**headers, "X-CSRF-Token": other_login["csrfToken"]}
                invalid = await owner.delete(path, headers=wrong_csrf)
                private = await other.delete(path, headers=wrong_csrf)
                assert invalid.status_code == 403
                assert invalid.json()["error"]["code"] == "CSRF_INVALID"
                assert private.status_code == 404

                first, replay = await asyncio.gather(
                    owner.delete(path, headers=headers), owner.delete(path, headers=headers)
                )
                assert first.status_code == replay.status_code == 200
                assert first.json() == replay.json()
                assert first.json()["resourceId"] == course["id"]
                assert first.json()["deleted"] is True
                assert first.json()["inputRevision"] == 3
                assert first.json()["counts"] == preview.json()["counts"]

                conflict = await owner.delete(path, headers={**headers, "X-Delete-Token": "other"})
                assert conflict.status_code == 409
                assert conflict.json()["error"]["code"] == "IDEMPOTENCY_CONFLICT"
                new_key = await owner.delete(path, headers={**headers, "Idempotency-Key": "new"})
                assert new_key.status_code == 404
                assert (await owner.get(path)).status_code == 404
                assert (await owner.get(f"{path}/delete-preview")).status_code == 404
                assert (await owner.get("/api/courses")).json() == {"items": [], "total": 0}
                async with app.state.runtime.engine.connect() as connection:
                    assert (
                        await connection.scalar(
                            text("SELECT input_revision FROM users WHERE id = :id"),
                            {"id": user["id"]},
                        )
                        == 3
                    )
            finally:
                for username in usernames:
                    await _delete_test_account(app, username)

    asyncio.run(exercise())


def test_course_delete_requires_an_unexpired_preview_of_the_current_version(database_url):
    username = f"delete{uuid4().hex[:20]}"
    signing_key = "test-only-course-delete-integration-signing-key"
    app = create_app(
        Settings(
            app_env="test",
            database_url=database_url,
            delete_preview_signing_key=SecretStr(signing_key),
        )
    )

    async def exercise():
        async with app.router.lifespan_context(app), _account_client(app) as client:
            await _register_account(client, username)
            try:
                login = await _login_account(client, username)
                csrf = {"X-CSRF-Token": login["csrfToken"]}
                created = await client.post(
                    "/api/courses",
                    json={"name": "操作系统", "examAt": None, "idempotencyKey": "new_course"},
                    headers=csrf,
                )
                assert created.status_code == 201, created.text
                path = f"/api/courses/{created.json()['id']}"
                preview = await client.get(f"{path}/delete-preview")
                assert preview.status_code == 200
                token = preview.json()["deleteToken"]
                signer = DeletePreviewSigner(signing_key.encode("utf-8"))
                now = datetime.now(UTC).replace(microsecond=0)
                claims = signer.verify(token, now)
                assert claims is not None
                expired = signer.sign(
                    claims.model_copy(update={"expires_at": now - timedelta(seconds=1)})
                )
                changed_impact = signer.sign(
                    claims.model_copy(
                        update={"impact_hash": DeleteImpact(material_ids=("m_01",)).fingerprint()}
                    )
                )
                wrong_course = signer.sign(claims.model_copy(update={"resource_id": str(uuid4())}))
                headers = {**csrf, "Idempotency-Key": "confirm", "X-Delete-Token": token}

                for invalid_token in (expired, changed_impact, wrong_course, token + "A"):
                    rejected = await client.delete(
                        path, headers={**headers, "X-Delete-Token": invalid_token}
                    )
                    assert rejected.status_code == 409
                    assert rejected.json()["error"]["code"] == "DELETE_PREVIEW_STALE"

                changed = await client.patch(
                    path, json={"revision": 1, "name": "操作系统 II"}, headers=csrf
                )
                assert changed.status_code == 200
                stale = await client.delete(path, headers=headers)
                assert stale.status_code == 409
                assert stale.json()["error"]["code"] == "VERSION_CONFLICT"
                assert (await client.get(path)).json() == changed.json()["course"]

                fresh = await client.get(f"{path}/delete-preview")
                assert fresh.status_code == 200
                deleted = await client.delete(
                    path, headers={**headers, "X-Delete-Token": fresh.json()["deleteToken"]}
                )
                assert deleted.status_code == 200
                assert deleted.json()["inputRevision"] == 3
            finally:
                await _delete_test_account(app, username)

    asyncio.run(exercise())


def _material_pdf(text_value):
    with pymupdf.open() as document:
        document.new_page().insert_text((40, 40), text_value)
        return document.tobytes()


def test_material_upload_is_atomic_and_idempotent(database_url, tmp_path, monkeypatch):
    username = f"material{uuid4().hex[:20]}"
    app = create_app(
        Settings(app_env="test", database_url=database_url, private_storage_path=tmp_path)
    )
    first = ("files", ("one.pdf", _material_pdf("first lesson"), "application/pdf"))
    second = ("files", ("two.pdf", _material_pdf("second lesson"), "application/pdf"))

    async def exercise():
        async with app.router.lifespan_context(app), _account_client(app) as client:
            try:
                await _register_account(client, username)
                session = await _login_account(client, username)
                headers = {"X-CSRF-Token": session["csrfToken"]}
                course = await client.post(
                    "/api/courses",
                    headers=headers,
                    json={"name": "测试课程", "examAt": None, "idempotencyKey": "course"},
                )
                assert course.status_code == 201, course.text
                course_id = course.json()["id"]
                consent = await client.post(
                    "/api/model-consents",
                    headers=headers,
                    json={
                        "purpose": "material_processing",
                        "courseIds": [course_id],
                        "dataCategories": ["course_text", "source_metadata"],
                        "idempotencyKey": "consent",
                    },
                )
                assert consent.status_code == 201, consent.text
                path = f"/api/courses/{course_id}/materials"
                fields = {"consentId": consent.json()["id"], "idempotencyKey": "upload"}
                invalid = await client.post(
                    path,
                    headers=headers,
                    data=fields,
                    files=[first, ("files", ("bad.pdf", b"bad pdf", "application/pdf"))],
                )
                assert invalid.status_code == 400, invalid.text
                assert invalid.json()["error"]["code"] == "INVALID_PDF"
                assert not list(tmp_path.rglob("*.pdf")) and not list(tmp_path.rglob("*.part"))

                storage = app.state.runtime.material_repository.files
                promote = storage.promote
                promoted = []

                async def fail_second_promotion(material_id):
                    if promoted:
                        raise ContractError("SERVICE_UNAVAILABLE", "测试中的存储写入失败。")
                    await promote(material_id)
                    promoted.append(material_id)

                with monkeypatch.context() as patched:
                    patched.setattr(storage, "promote", fail_second_promotion)
                    storage_error = await client.post(
                        path, headers=headers, data=fields, files=[first, second]
                    )
                assert storage_error.status_code == 503 and len(promoted) == 1
                assert not list(tmp_path.rglob("*.pdf")) and not list(tmp_path.rglob("*.part"))
                assert (await client.get(path)).json() == {"items": [], "total": 0}

                submitted, repeated = await asyncio.gather(
                    *(
                        client.post(path, headers=headers, data=fields, files=[first, second])
                        for _ in range(2)
                    )
                )
                assert submitted.status_code == repeated.status_code == 202, submitted.text
                assert submitted.json() == repeated.json()
                receipts = submitted.json()["jobs"]
                assert len(receipts) == 2 and all(job["status"] == "pending" for job in receipts)
                assert {file.stem for file in tmp_path.glob("*.pdf")} == {
                    job["resourceId"] for job in receipts
                }
                listing = await client.get(path)
                assert listing.status_code == 200, listing.text
                assert listing.json()["total"] == 2
                assert {item["jobId"] for item in listing.json()["items"]} == {
                    job["jobId"] for job in receipts
                }
                material_path = f"/api/materials/{receipts[0]['resourceId']}"
                original = await client.get(f"{material_path}/content")
                assert original.status_code == 200 and original.content == first[1][1]
                assert original.headers["content-type"] == "application/pdf"
                assert original.headers["cache-control"] == "private, no-store"
                part = await client.get(f"{material_path}/content", headers={"Range": "bytes=0-7"})
                assert part.status_code == 206 and part.content == original.content[:8]
                assert part.headers["Content-Range"] == f"bytes 0-7/{len(original.content)}"
                outside = await client.get(
                    f"{material_path}/content", headers={"Range": "bytes=999999-"}
                )
                assert outside.status_code == 416
                assert outside.headers["Content-Range"] == f"bytes */{len(original.content)}"
                assert outside.json()["error"]["code"] == "INVALID_INPUT"
                pending = await client.get(
                    f"{material_path}/pages", params={"fromPage": 1, "toPage": 1}
                )
                assert pending.status_code == 409
                async with app.state.runtime.engine.connect() as connection:
                    assert (
                        await connection.scalar(
                            text(
                                "SELECT count(*) FROM jobs JOIN materials "
                                "ON materials.id = jobs.material_id "
                                "WHERE course_id = :course AND jobs.status = 'pending'"
                            ),
                            {"course": course_id},
                        )
                        == 2
                    )

                conflict = await client.post(
                    path, headers=headers, data=fields, files=[second, first]
                )
                assert conflict.status_code == 409
                assert conflict.json()["error"]["code"] == "IDEMPOTENCY_CONFLICT"
                duplicate = await client.post(
                    path, headers=headers, data={**fields, "idempotencyKey": "new"}, files=[first]
                )
                assert duplicate.status_code == 409
                assert duplicate.json()["error"]["code"] == "INVALID_STATE"

                extra = await client.post(
                    path,
                    headers=headers,
                    data={**fields, "idempotencyKey": "more"},
                    files=[
                        (
                            "files",
                            (
                                f"lesson-{index}.pdf",
                                _material_pdf(f"lesson {index}"),
                                "application/pdf",
                            ),
                        )
                        for index in (3, 4)
                    ],
                )
                assert extra.status_code == 202, extra.text
                queue = PostgresMaterialJobs(app.state.runtime.sessions)
                claims = await asyncio.gather(
                    *(queue.claim(f"worker-{index}") for index in range(4))
                )
                running = [claim for claim in claims if claim is not None]
                assert len(running) == 3
                first_lease = running[0]
                async with app.state.runtime.engine.begin() as connection:
                    for table in ("jobs", "ai_slots"):
                        key = "id" if table == "jobs" else "job_id"
                        await connection.execute(
                            text(
                                f"UPDATE {table} SET lease_expires_at = "
                                "now() - interval '1 second' "
                                f"WHERE {key} = :job"
                            ),
                            {"job": first_lease.job_id},
                        )
                reclaimed = await queue.claim("takeover-worker")
                assert reclaimed is not None and reclaimed.job_id == first_lease.job_id
                assert reclaimed.generation == first_lease.generation + 1
                assert await queue.heartbeat(first_lease) is False
            finally:
                await _delete_test_account(app, username)

    asyncio.run(exercise())


def test_material_worker_reprocess_and_confirmed_deletion(database_url, tmp_path):
    usernames = [f"material{uuid4().hex[:20]}" for _ in range(2)]
    app = create_app(
        Settings(app_env="test", database_url=database_url, private_storage_path=tmp_path)
    )

    class TestEmbedding:
        def __init__(self, *, fail=False):
            self.fail = fail

        def passages(self, page_text):
            if self.fail:
                raise ContractError("EMBEDDING_FAILED", "测试中的向量化失败。")
            return [page_text, "Processes run in turn."]

        def vectors(self, passages):
            return [[1.0, 0.0] + [0.0] * 382, [0.0, 1.0] + [0.0] * 382]

        def query_vector(self, query):
            return [0.0, 1.0] + [0.0] * 382

    class TestModel:
        async def generate_structured(self, ctx, request):
            chunks = [
                str(uuid5(UUID(ctx.allowed_material_id), f"{ctx.input_revision}:1:{index}"))
                for index in range(2)
            ]
            return ModelResponse(
                model_id="test-model",
                output=KnowledgeOutput(
                    schema_version="1.0",
                    knowledge_points=[
                        KnowledgeCandidate(
                            local_key="one",
                            title="Lesson",
                            chapter="Test",
                            description="An example lesson.",
                            source_chunk_ids=chunks,
                        )
                    ],
                ),
                usage=ModelUsage(input_tokens=5, output_tokens=5),
                latency_ms=1,
                cost_micros=0,
            )

    async def exercise():
        async with (
            app.router.lifespan_context(app),
            _account_client(app) as client,
            _account_client(app) as other,
        ):
            try:
                for account, username in zip((client, other), usernames, strict=True):
                    await _register_account(account, username)
                login = await _login_account(client, usernames[0])
                stranger = await _login_account(other, usernames[1])
                headers = {"X-CSRF-Token": login["csrfToken"]}
                course = await client.post(
                    "/api/courses",
                    headers=headers,
                    json={
                        "name": "课程",
                        "examAt": None,
                        "idempotencyKey": "course",
                    },
                )
                assert course.status_code == 201, course.text
                course_id = course.json()["id"]
                consent = await client.post(
                    "/api/model-consents",
                    headers=headers,
                    json={
                        "purpose": "material_processing",
                        "courseIds": [course_id],
                        "dataCategories": ["course_text", "source_metadata"],
                        "idempotencyKey": "consent",
                    },
                )
                assert consent.status_code == 201, consent.text
                consent_id = consent.json()["id"]
                with pymupdf.open() as pdf:
                    pdf.new_page().insert_text((40, 40), "A lesson with readable text")
                    pdf.new_page()
                    body = pdf.tobytes()
                upload = await client.post(
                    f"/api/courses/{course_id}/materials",
                    headers=headers,
                    data={"idempotencyKey": "upload", "consentId": consent_id},
                    files={"files": ("讲义.pdf", body, "application/pdf")},
                )
                assert upload.status_code == 202, upload.text
                (receipt,) = upload.json()["jobs"]
                material_id = receipt["resourceId"]
                path = f"/api/materials/{material_id}"
                search_path = f"/api/courses/{course_id}/search"
                knowledge_path = f"/api/courses/{course_id}/knowledge-points"
                empty_points = await client.get(knowledge_path)
                assert empty_points.status_code == 200, empty_points.text
                assert empty_points.json() == {"items": [], "total": 0}
                assert (await other.get(knowledge_path)).status_code == 404
                empty = await client.post(search_path, headers=headers, json={"query": "lesson"})
                assert empty.status_code == 200, empty.text
                assert empty.json() == {"items": [], "total": 0}
                pages_query = {"fromPage": 1, "toPage": 2}
                assert (await other.get(f"{path}/content")).status_code == 404
                assert (await other.get(f"{path}/pages", params=pages_query)).status_code == 404
                assert (await other.get(f"{path}/delete-preview")).status_code == 404

                runtime = app.state.runtime
                runtime.materials.query_embedding = TestEmbedding()
                jobs = PostgresMaterialJobs(runtime.sessions)
                ctx = await jobs.claim("test-worker-1")
                assert ctx is not None and ctx.job_id == receipt["jobId"]
                await execute_material_job(
                    jobs,
                    ctx,
                    PostgresMaterialProcessing(
                        jobs, runtime.material_repository.files, TestEmbedding(fail=True)
                    ),
                    TestModel(),
                )
                preview_before = await client.get(f"{path}/delete-preview")
                assert preview_before.status_code == 200, preview_before.text
                assert preview_before.json()["counts"]["knowledgePoints"] == 0

                for _ in range(2):
                    reprocessed = await client.post(
                        f"{path}/reprocess",
                        headers=headers,
                        json={
                            "revision": 1,
                            "consentId": consent_id,
                            "idempotencyKey": "retry-material",
                        },
                    )
                    assert reprocessed.status_code == 202, reprocessed.text
                    assert reprocessed.json()["resourceId"] == material_id
                    if _ == 0:
                        new_job = reprocessed.json()["jobId"]
                    else:
                        assert reprocessed.json()["jobId"] == new_job
                assert new_job != receipt["jobId"]
                ctx = await jobs.claim("test-worker-2")
                assert ctx is not None and ctx.job_id == new_job and ctx.input_revision == 2
                await execute_material_job(
                    jobs,
                    ctx,
                    PostgresMaterialProcessing(
                        jobs, runtime.material_repository.files, TestEmbedding()
                    ),
                    TestModel(),
                )
                pages = await client.get(f"{path}/pages", params=pages_query)
                assert pages.status_code == 200, pages.text
                assert pages.json()["pages"] == [
                    {"page": 1, "text": "A lesson with readable text", "parsed": True},
                    {"page": 2, "text": None, "parsed": False},
                ]
                assert pages.json()["totalPages"] == 2
                chunk_id = str(uuid5(UUID(material_id), f"{ctx.input_revision}:1:0"))
                source_path = f"/api/sources/{chunk_id}"
                source_metadata = {
                    "chunkId": chunk_id,
                    "materialId": material_id,
                    "fileName": "讲义.pdf",
                    "page": 1,
                    "valid": True,
                }
                source = await client.get(source_path)
                assert source.status_code == 200, source.text
                assert source.json() == source_metadata
                assert source.headers["Cache-Control"] == "private, no-store"
                generated = await client.get(knowledge_path, params={"included": "true"})
                assert generated.status_code == 200, generated.text
                assert generated.headers["Cache-Control"] == "private, no-store"
                assert generated.json()["total"] == 1
                (generated_point,) = generated.json()["items"]
                assert generated_point["origin"] == "generated"
                assert generated_point["included"] is True
                assert generated_point["eligibleForAssessment"] is True
                assert len(generated_point["sources"]) == 2
                assert source_metadata in generated_point["sources"]
                assert all(source["valid"] for source in generated_point["sources"])

                manual = {
                    "title": "Manual",
                    "chapter": "Test",
                    "included": False,
                    "idempotencyKey": "manual-point",
                }
                created = await client.post(knowledge_path, headers=headers, json=manual)
                assert created.status_code == 201, created.text
                manual_id = created.json()["id"]
                replay = await client.post(knowledge_path, headers=headers, json=manual)
                assert replay.status_code == 201 and replay.json() == created.json()
                changed_request = await client.post(
                    knowledge_path, headers=headers, json={**manual, "title": "Different"}
                )
                assert changed_request.status_code == 409
                assert changed_request.json()["error"]["code"] == "IDEMPOTENCY_CONFLICT"
                duplicate = await client.post(
                    knowledge_path,
                    headers=headers,
                    json={**manual, "title": "ＭＡＮＵＡＬ", "idempotencyKey": "duplicate-point"},
                )
                assert duplicate.status_code == 409
                assert duplicate.json()["error"]["code"] == "INVALID_STATE"
                invalid_source = await client.post(
                    knowledge_path,
                    headers=headers,
                    json={
                        **manual,
                        "title": "Bad source",
                        "idempotencyKey": "invalid-source",
                        "sourceChunkIds": [str(uuid4())],
                    },
                )
                assert invalid_source.status_code == 422
                assert invalid_source.json()["error"]["code"] == "INVALID_SOURCE"
                excluded = await client.get(knowledge_path, params={"included": "false"})
                assert excluded.status_code == 200, excluded.text
                assert excluded.json()["total"] == 1
                (excluded_point,) = excluded.json()["items"]
                assert excluded_point["id"] == manual_id
                assert excluded_point["origin"] == "manual"
                assert excluded_point["included"] is False
                assert excluded_point["sources"] == []
                assert excluded_point["eligibleForAssessment"] is False
                unfiltered = await client.get(knowledge_path)
                assert unfiltered.json() == {"items": [generated_point, excluded_point], "total": 2}
                invalid_filter = await client.get(knowledge_path, params={"included": "invalid"})
                assert invalid_filter.status_code == 422

                manual_path = f"/api/knowledge-points/{manual_id}"
                linked = await client.patch(
                    manual_path, headers=headers, json={"revision": 1, "sourceChunkIds": [chunk_id]}
                )
                assert linked.status_code == 200, linked.text
                assert linked.json()["knowledgePoint"]["eligibleForAssessment"] is True
                assert linked.json()["knowledgePoint"]["origin"] == "manual"
                cleared = await client.patch(
                    manual_path, headers=headers, json={"revision": 2, "sourceChunkIds": []}
                )
                assert cleared.status_code == 200, cleared.text
                assert cleared.json()["knowledgePoint"]["sources"] == []
                assert cleared.json()["inputRevision"] == linked.json()["inputRevision"]

                edit_path = f"/api/knowledge-points/{generated_point['id']}"
                edit = {
                    "revision": generated_point["revision"],
                    "title": "Edited lesson",
                    "sourceChunkIds": [chunk_id],
                }
                denied_edit = await other.patch(
                    edit_path, headers={"X-CSRF-Token": stranger["csrfToken"]}, json=edit
                )
                assert denied_edit.status_code == 404
                invalid_edit = await client.patch(
                    edit_path, headers=headers, json={**edit, "sourceChunkIds": [str(uuid4())]}
                )
                assert invalid_edit.status_code == 422
                assert invalid_edit.json()["error"]["code"] == "INVALID_SOURCE"
                saved = await client.patch(edit_path, headers=headers, json=edit)
                assert saved.status_code == 200, saved.text
                updated_point = saved.json()["knowledgePoint"]
                assert updated_point == {
                    **generated_point,
                    "title": "Edited lesson",
                    "sources": [source_metadata],
                    "revision": 2,
                }
                assert saved.json()["planImpact"]["reviewSuggested"] is True
                no_op = await client.patch(edit_path, headers=headers, json={**edit, "revision": 2})
                assert no_op.json()["knowledgePoint"] == updated_point
                assert no_op.json()["inputRevision"] == saved.json()["inputRevision"]
                stale_edit = await client.patch(edit_path, headers=headers, json=edit)
                assert stale_edit.status_code == 409
                assert stale_edit.json()["error"]["code"] == "VERSION_CONFLICT"
                async with runtime.engine.connect() as connection:
                    audit = await connection.execute(
                        text(
                            "SELECT before, after FROM knowledge_edits "
                            "WHERE knowledge_point_id = :id"
                        ),
                        {"id": generated_point["id"]},
                    )
                    before, after = audit.one()
                    assert before["title"] == generated_point["title"]
                    assert len(before["source_chunk_ids"]) == 2
                    assert after["source_chunk_ids"] == [chunk_id]
                    refs = await connection.execute(
                        text(
                            'SELECT "current" FROM knowledge_sources WHERE knowledge_point_id = :id'
                        ),
                        {"id": generated_point["id"]},
                    )
                    assert sorted(refs.scalars().all()) == [False, True]
                generated_point = updated_point

                missing_source = await client.get(f"/api/sources/{uuid4()}")
                other_source = await other.get(source_path)
                assert missing_source.status_code == other_source.status_code == 404
                assert missing_source.json()["error"]["code"] == "NOT_FOUND"
                assert other_source.json()["error"]["code"] == "NOT_FOUND"
                first = await client.post(
                    search_path, headers=headers, json={"query": "lesson", "limit": 1}
                )
                last = await client.post(
                    search_path, headers=headers, json={"query": "lesson", "limit": 1, "offset": 1}
                )
                assert first.status_code == last.status_code == 200, (first.text, last.text)
                assert first.json()["total"] == last.json()["total"] == 2
                (first_hit,) = first.json()["items"]
                (last_hit,) = last.json()["items"]
                assert {first_hit["text"], last_hit["text"]} == {
                    "A lesson with readable text",
                    "Processes run in turn.",
                }
                assert first_hit["chunkId"] < last_hit["chunkId"]
                assert first_hit["score"] == last_hit["score"] == 0.5
                beyond = await client.post(
                    search_path, headers=headers, json={"query": "lesson", "offset": 2}
                )
                assert beyond.json() == {"items": [], "total": 2}
                legacy = await client.post(
                    search_path, headers=headers, json={"query": "lesson", "topK": 1}
                )
                assert legacy.status_code == 422
                stranger_search = await other.post(
                    search_path,
                    headers={"X-CSRF-Token": stranger["csrfToken"]},
                    json={"query": "lesson"},
                )
                assert stranger_search.status_code == 404

                with pymupdf.open() as pdf:
                    pdf.new_page().insert_text((40, 40), "Another lesson for the active tool job")
                    tool_pdf = pdf.tobytes()
                tool_upload = await client.post(
                    f"/api/courses/{course_id}/materials",
                    headers=headers,
                    data={"idempotencyKey": "tool-job", "consentId": consent_id},
                    files={"files": ("工具检索.pdf", tool_pdf, "application/pdf")},
                )
                assert tool_upload.status_code == 202, tool_upload.text
                tool_ctx = await jobs.claim("test-read-tools")
                assert (
                    tool_ctx is not None
                    and tool_ctx.job_id == tool_upload.json()["jobs"][0]["jobId"]
                )
                tools = MaterialReadTools(tool_ctx, jobs, TestEmbedding())
                with pytest.raises(ToolError) as forbidden:
                    await tools.search_course_chunks(tool_ctx, str(uuid4()), "lesson")
                assert forbidden.value.code == "FORBIDDEN"
                with pytest.raises(ToolError) as unknown:
                    await tools.resolve_source(tool_ctx, chunk_id)
                assert unknown.value.code == "NOT_FOUND"
                matches = await tools.search_course_chunks(tool_ctx, course_id, "lesson", top_k=1)
                assert matches.total == 1
                (tool_hit,) = matches.items
                assert tool_hit.text == "Processes run in turn." and tool_hit.score == 1.0
                evidence = await tools.resolve_source(tool_ctx, tool_hit.chunk_id)
                assert evidence.valid and evidence.material_id == material_id

                preview = await client.get(f"{path}/delete-preview")
                assert preview.status_code == 200, preview.text
                assert preview.json()["counts"]["knowledgePoints"] == 1

                delete_headers = {
                    **headers,
                    "Idempotency-Key": "delete",
                    "X-Delete-Token": preview.json()["deleteToken"],
                }
                stale_headers = {
                    **delete_headers,
                    "X-Delete-Token": preview_before.json()["deleteToken"],
                }
                stale = await client.delete(path, headers=stale_headers)
                assert (
                    stale.status_code == 409
                    and stale.json()["error"]["code"] == "DELETE_PREVIEW_STALE"
                )
                assert (
                    await other.delete(
                        path, headers={**delete_headers, "X-CSRF-Token": stranger["csrfToken"]}
                    )
                ).status_code == 404
                deleted = await client.delete(path, headers=delete_headers)
                assert deleted.status_code == 200, deleted.text
                assert (await client.delete(path, headers=delete_headers)).json() == deleted.json()
                unavailable = await client.get(f"{path}/content")
                assert unavailable.status_code == 409
                assert unavailable.json()["error"]["code"] == "INVALID_STATE"
                assert (await client.get(f"{path}/pages", params=pages_query)).status_code == 404
                history = await client.get(source_path)
                assert history.status_code == 200, history.text
                assert history.json() == {**source_metadata, "valid": False}
                assert (await other.get(source_path)).status_code == 404
                historical_points = await client.get(knowledge_path, params={"included": "true"})
                assert historical_points.status_code == 200, historical_points.text
                # Historical source metadata is retained, but a generated point
                # with no other current source must leave the course.
                assert historical_points.json() == {"items": [], "total": 0}
                assert (
                    await client.patch(edit_path, headers=headers, json=edit)
                ).status_code == 404
                after_delete = await client.post(
                    search_path, headers=headers, json={"query": "lesson"}
                )
                assert after_delete.json() == {"items": [], "total": 0}
                with pytest.raises(ToolError) as invalidated:
                    await tools.resolve_source(tool_ctx, tool_hit.chunk_id)
                assert invalidated.value.code == "INVALID_SOURCE"
                async with runtime.engine.begin() as connection:
                    await connection.execute(
                        text("UPDATE jobs SET tool_calls=29 WHERE id=:id"), {"id": tool_ctx.job_id}
                    )
                assert (await tools.search_course_chunks(tool_ctx, course_id, "lesson")).total == 0
                reopened_tools = MaterialReadTools(tool_ctx, jobs, TestEmbedding())
                with pytest.raises(ToolError) as exhausted:
                    await reopened_tools.search_course_chunks(tool_ctx, course_id, "lesson")
                assert exhausted.value.code == "LIMIT_EXCEEDED"
                revoked = await client.delete(f"/api/model-consents/{consent_id}", headers=headers)
                assert revoked.status_code == 204, revoked.text
                with pytest.raises(ToolError) as revoked_tool:
                    await tools.search_course_chunks(tool_ctx, course_id, "lesson")
                assert revoked_tool.value.code == "MODEL_CONSENT_REVOKED"
                remaining = (await client.get(f"/api/courses/{course_id}/materials")).json()[
                    "items"
                ]
                assert [item["id"] for item in remaining] == [tool_ctx.allowed_material_id]
                assert not (tmp_path / f"{material_id}.pdf").exists()
                async with runtime.engine.connect() as connection:
                    snapshot = await connection.execute(
                        text(
                            "SELECT valid, text, embedding IS NULL AS cleared FROM material_chunks "
                            "WHERE material_id = :id"
                        ),
                        {"id": material_id},
                    )
                    assert snapshot.all() == [(False, None, True)] * 2
            finally:
                for username in usernames:
                    await _delete_test_account(app, username)

    asyncio.run(exercise())


def test_model_consent_lifecycle_is_transactional_and_scoped_to_the_account(database_url):
    usernames = [f"consent{uuid4().hex[:20]}" for _ in range(2)]
    app = create_app(Settings(app_env="test", database_url=database_url))
    consents_path = "/api/model-consents"

    async def create_course(client, headers, key="course"):
        response = await client.post(
            "/api/courses",
            json={"name": "测试课程", "examAt": None, "idempotencyKey": key},
            headers=headers,
        )
        assert response.status_code == 201, response.text
        return response.json()["id"]

    async def exercise():
        async with (
            app.router.lifespan_context(app),
            _account_client(app) as owner,
            _account_client(app) as owner_retry,
            _account_client(app) as other,
        ):
            try:
                for client, username in zip((owner, other), usernames, strict=True):
                    await _register_account(client, username)
                owner_login = await _login_account(owner, usernames[0])
                retry_login = await _login_account(owner_retry, usernames[0])
                other_login = await _login_account(other, usernames[1])
                owner_headers = {"X-CSRF-Token": owner_login["csrfToken"]}
                retry_headers = {"X-CSRF-Token": retry_login["csrfToken"]}
                other_headers = {"X-CSRF-Token": other_login["csrfToken"]}
                owner_course = await create_course(owner, owner_headers)
                other_course = await create_course(other, other_headers)
                payload = {
                    "purpose": "material_processing",
                    "courseIds": [owner_course],
                    "dataCategories": ["course_text", "source_metadata"],
                    "idempotencyKey": "same-key",
                }

                created, replayed = await asyncio.gather(
                    owner.post(consents_path, json=payload, headers=owner_headers),
                    owner_retry.post(consents_path, json=payload, headers=retry_headers),
                )
                assert created.status_code == replayed.status_code == 201, created.text
                assert created.json() == replayed.json()
                active = created.json()
                conflict = await owner.post(
                    consents_path, json={**payload, "expiresInSeconds": 60}, headers=owner_headers
                )
                assert conflict.status_code == 409
                assert conflict.json()["error"]["code"] == "IDEMPOTENCY_CONFLICT"

                for inaccessible_course in (owner_course, str(uuid4()), "course_missing"):
                    rejected = await other.post(
                        consents_path,
                        json={**payload, "courseIds": [inaccessible_course]},
                        headers=other_headers,
                    )
                    assert rejected.status_code == 404
                    assert rejected.json()["error"]["code"] == "NOT_FOUND"
                independent = await other.post(
                    consents_path,
                    json={**payload, "courseIds": [other_course]},
                    headers=other_headers,
                )
                assert independent.status_code == 201, independent.text
                other_listing = await other.get(consents_path)
                assert other_listing.json() == {"items": [independent.json()], "total": 1}

                expiring = await owner.post(
                    consents_path,
                    json={
                        **payload,
                        "courseIds": [await create_course(owner, owner_headers, "expire")],
                        "idempotencyKey": "expire",
                    },
                    headers=owner_headers,
                )
                revoking = await owner.post(
                    consents_path,
                    json={
                        **payload,
                        "courseIds": [await create_course(owner, owner_headers, "revoke")],
                        "idempotencyKey": "revoke",
                    },
                    headers=owner_headers,
                )
                assert expiring.status_code == revoking.status_code == 201
                expired, revoked = expiring.json(), revoking.json()
                revoke_path = f"{consents_path}/{revoked['id']}"
                missing_csrf = await owner.delete(revoke_path)
                assert missing_csrf.status_code == 403
                assert missing_csrf.json()["error"]["code"] == "CSRF_INVALID"
                assert (await other.delete(revoke_path, headers=other_headers)).status_code == 404
                revoked_response = await owner.delete(revoke_path, headers=owner_headers)
                assert revoked_response.status_code == 204
                assert revoked_response.content == b""

                engine = app.state.runtime.engine
                async with engine.begin() as connection:
                    await connection.execute(
                        text(
                            "UPDATE model_consents SET "
                            "created_at = date_trunc('second', now()) - interval '3 days', "
                            "expires_at = date_trunc('second', now()) - interval '2 days' "
                            "WHERE id = :id"
                        ),
                        {"id": expired["id"]},
                    )
                    first_revoked_at = await connection.scalar(
                        text(
                            "UPDATE model_consents SET "
                            "created_at = date_trunc('second', now()) - interval '2 days', "
                            "expires_at = date_trunc('second', now()) - interval '1 day', "
                            "revoked_at = date_trunc('second', now()) - interval '1 day' "
                            "WHERE id = :id AND revoked_at IS NOT NULL RETURNING revoked_at"
                        ),
                        {"id": revoked["id"]},
                    )
                assert first_revoked_at is not None
                assert (
                    await owner_retry.delete(revoke_path, headers=retry_headers)
                ).status_code == 204
                async with engine.connect() as connection:
                    assert (
                        await connection.scalar(
                            text("SELECT revoked_at FROM model_consents WHERE id = :id"),
                            {"id": revoked["id"]},
                        )
                        == first_revoked_at
                    )

                for expected_status, consent in [
                    ("active", active),
                    ("expired", expired),
                    ("revoked", revoked),
                ]:
                    filtered = await owner.get(consents_path, params={"status": expected_status})
                    assert filtered.status_code == 200, filtered.text
                    assert filtered.json()["total"] == 1
                    assert [(item["id"], item["status"]) for item in filtered.json()["items"]] == [
                        (consent["id"], expected_status)
                    ]
                page = await owner.get(consents_path, params={"limit": 1, "offset": 1})
                assert page.json()["total"] == 3
                assert [item["id"] for item in page.json()["items"]] == [revoked["id"]]
                empty_page = await owner.get(consents_path, params={"offset": 10**20})
                assert empty_page.json() == {"items": [], "total": 3}

                global_payload = {
                    "purpose": "ai_learning_v1",
                    "courseIds": [],
                    "expiresInSeconds": -1,
                    "dataCategories": [
                        "course_text",
                        "source_metadata",
                        "knowledge_summary",
                        "mastery_summary",
                        "exam_schedule",
                        "availability",
                        "task_progress",
                        "user_question",
                    ],
                }

                async def enable(client, headers, key):
                    result = await client.post(
                        consents_path,
                        json={**global_payload, "idempotencyKey": key},
                        headers=headers,
                    )
                    assert result.status_code == 201, result.text
                    return result.json()

                first, second = await asyncio.gather(
                    enable(owner, owner_headers, "global"),
                    enable(owner_retry, retry_headers, "global-retry"),
                )
                assert first == second
                assert first["expiresAt"] == "9999-01-01T00:00:00Z"
                future = await create_course(owner, owner_headers, "future")
                async with AsyncSession(engine) as db:
                    user_id = str(
                        await db.scalar(
                            text("SELECT user_id FROM courses WHERE id = :id"), {"id": future}
                        )
                    )
                    now = datetime.now(UTC)
                    for check in (
                        require_material_consent,
                        require_assessment_consent,
                        require_course_question_consent,
                    ):
                        await check(db, user_id, future, first["id"], now)
                    await require_plan_consent(
                        db, user_id, [owner_course, future], first["id"], now
                    )
                path = f"{consents_path}/{first['id']}"
                assert (await other.delete(path, headers=other_headers)).status_code == 404
                assert (await owner.delete(path, headers=owner_headers)).status_code == 204
                assert (await owner.get(consents_path + "?status=active")).json()["total"] == 0
                assert (await other.get(consents_path + "?status=active")).json()["total"] == 1
                renewed = await enable(owner, owner_headers, "renew")
                assert renewed["id"] != first["id"]
                disable_qa = f"{consents_path}/{renewed['id']}?purpose=course_question"
                assert (await owner.delete(disable_qa, headers=owner_headers)).status_code == 204
                assert (await owner.delete(disable_qa, headers=owner_headers)).status_code == 204
                items = (await owner.get(consents_path + "?status=active")).json()["items"]
                by_purpose = {item["purpose"]: item["id"] for item in items}
                assert len(items) == 3 and set(by_purpose) == {
                    "material_processing",
                    "plan_generation",
                    "assessment_generation",
                }
                async with AsyncSession(engine) as db:
                    await require_plan_consent(
                        db, user_id, [owner_course, future], by_purpose["plan_generation"], now
                    )
                    await require_material_consent(
                        db, user_id, future, by_purpose["material_processing"], now
                    )
                    await require_assessment_consent(
                        db, user_id, future, by_purpose["assessment_generation"], now
                    )
                qa = await owner.post(
                    consents_path,
                    headers=owner_headers,
                    json={
                        "purpose": "course_question",
                        "courseIds": [],
                        "expiresInSeconds": -1,
                        "dataCategories": ["course_text", "source_metadata", "user_question"],
                        "idempotencyKey": "restore-qa",
                    },
                )
                assert qa.status_code == 201, qa.text
                async with AsyncSession(engine) as db:
                    await require_course_question_consent(db, user_id, future, qa.json()["id"], now)
                assert (await owner.get(consents_path + "?status=active")).json()["total"] == 4
            finally:
                for username in usernames:
                    await _delete_test_account(app, username)

    asyncio.run(exercise())


def test_course_creation_replays_original_response_and_scopes_keys_to_the_account(database_url):
    usernames = [f"course{uuid4().hex[:20]}" for _ in range(2)]
    app = create_app(Settings(app_env="test", database_url=database_url))
    payload = {"name": "数据结构", "examAt": "2026-12-19T09:00:00+08:00", "idempotencyKey": "same"}

    async def exercise():
        async with (
            app.router.lifespan_context(app),
            _account_client(app) as first,
            _account_client(app) as other,
        ):
            try:
                first_user = await _register_account(first, usernames[0])
                await _register_account(other, usernames[1])
                first_login = await _login_account(first, usernames[0])
                other_login = await _login_account(other, usernames[1])
                first_headers = {"X-CSRF-Token": first_login["csrfToken"]}
                other_headers = {"X-CSRF-Token": other_login["csrfToken"]}

                created, repeated = await asyncio.gather(
                    first.post("/api/courses", json=payload, headers=first_headers),
                    first.post("/api/courses", json=payload, headers=first_headers),
                )
                assert created.status_code == repeated.status_code == 201
                course = created.json()
                assert repeated.json() == course
                assert course["examAt"] == "2026-12-19T01:00:00Z"

                async with app.state.runtime.engine.begin() as connection:
                    await connection.execute(
                        text("UPDATE courses SET name = '已修改' WHERE id = :id"),
                        {"id": course["id"]},
                    )
                    assert (
                        await connection.scalar(
                            text("SELECT input_revision FROM users WHERE id = :id"),
                            {"id": first_user["id"]},
                        )
                        == 2
                    )

                replay = await first.post("/api/courses", json=payload, headers=first_headers)
                assert replay.status_code == 201
                assert replay.json() == course
                conflict = await first.post(
                    "/api/courses", json={**payload, "priority": 4}, headers=first_headers
                )
                invalid = await first.post("/api/courses", json=payload, headers=other_headers)
                assert conflict.status_code == 409
                assert conflict.json()["error"]["code"] == "IDEMPOTENCY_CONFLICT"
                assert invalid.status_code == 403
                assert invalid.json()["error"]["code"] == "CSRF_INVALID"

                independent = await other.post("/api/courses", json=payload, headers=other_headers)
                assert independent.status_code == 201
                assert independent.json()["id"] != course["id"]
            finally:
                for username in usernames:
                    await _delete_test_account(app, username)

    asyncio.run(exercise())


def test_course_creation_serializes_the_limit_across_sessions(database_url):
    username = f"limit{uuid4().hex[:20]}"
    app = create_app(Settings(app_env="test", database_url=database_url))

    async def exercise():
        async with (
            app.router.lifespan_context(app),
            _account_client(app) as first,
            _account_client(app) as second,
        ):
            user = await _register_account(first, username)
            try:
                first_login = await _login_account(first, username)
                second_login = await _login_account(second, username)
                first_headers = {"X-CSRF-Token": first_login["csrfToken"]}
                second_headers = {"X-CSRF-Token": second_login["csrfToken"]}
                initial = {"name": "课程", "examAt": None, "idempotencyKey": "course-0"}
                for index in range(9):
                    created = await first.post(
                        "/api/courses",
                        json={**initial, "idempotencyKey": f"course-{index}"},
                        headers=first_headers,
                    )
                    assert created.status_code == 201, created.text

                responses = await asyncio.gather(
                    first.post(
                        "/api/courses",
                        json={**initial, "idempotencyKey": "ten"},
                        headers=first_headers,
                    ),
                    second.post(
                        "/api/courses",
                        json={**initial, "idempotencyKey": "eleven"},
                        headers=second_headers,
                    ),
                )
                success, limited = sorted(responses, key=lambda response: response.status_code)
                assert (success.status_code, limited.status_code) == (201, 422)
                assert limited.json()["error"]["code"] == "LIMIT_EXCEEDED"
                assert limited.json()["error"]["details"] == {"limit": 10, "actual": 11}

                replay = await second.post("/api/courses", json=initial, headers=second_headers)
                assert replay.status_code == 201
                async with app.state.runtime.engine.connect() as connection:
                    assert (
                        await connection.scalar(
                            text("SELECT count(*) FROM courses WHERE user_id = :id"),
                            {"id": user["id"]},
                        )
                        == 10
                    )
                    assert (
                        await connection.scalar(
                            text("SELECT input_revision FROM users WHERE id = :id"),
                            {"id": user["id"]},
                        )
                        == 11
                    )
            finally:
                await _delete_test_account(app, username)

    asyncio.run(exercise())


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


@pytest.mark.parametrize("expiry", ["idle", "absolute"])
def test_current_user_caps_idle_extension_and_rejects_expired_sessions(database_url, expiry):
    username = f"profile{uuid4().hex[:20]}"
    app = create_app(Settings(app_env="test", database_url=database_url))

    async def exercise():
        async with app.router.lifespan_context(app), _account_client(app) as client:
            profile = await _register_account(client, username)
            try:
                login = await _login_account(client, username)
                token_hash = sha256(client.cookies["ep_session"].encode("ascii")).digest()
                async with app.state.runtime.engine.begin() as connection:
                    await connection.execute(
                        text(
                            "UPDATE sessions SET idle_expires_at = now() + interval '2 minutes', "
                            "absolute_expires_at = now() + interval '5 minutes' "
                            "WHERE token_hash = :hash"
                        ),
                        {"hash": token_hash},
                    )

                me = await client.get("/api/users/me")
                assert me.status_code == 200
                assert me.json() == {"user": profile, "csrfToken": login["csrfToken"]}
                async with app.state.runtime.engine.begin() as connection:
                    result = await connection.execute(
                        text(
                            "SELECT idle_expires_at, absolute_expires_at FROM sessions "
                            "WHERE token_hash = :hash"
                        ),
                        {"hash": token_hash},
                    )
                    checked_session = result.one()
                    assert checked_session.idle_expires_at == checked_session.absolute_expires_at
                    await connection.execute(
                        text(
                            "UPDATE sessions SET "
                            "idle_expires_at = CASE WHEN :idle THEN now() "
                            "ELSE idle_expires_at END, "
                            "absolute_expires_at = CASE WHEN :idle THEN absolute_expires_at "
                            "ELSE now() END "
                            "WHERE token_hash = :hash"
                        ),
                        {"hash": token_hash, "idle": expiry == "idle"},
                    )
                expired = await client.get("/api/users/me")
                assert expired.status_code == 401
                assert expired.json()["error"]["code"] == "UNAUTHENTICATED"
            finally:
                await _delete_test_account(app, username)

    asyncio.run(exercise())


def test_nickname_update_uses_account_revision_and_session_csrf(database_url):
    username = f"nickname{uuid4().hex[:20]}"
    app = create_app(Settings(app_env="test", database_url=database_url))

    async def exercise():
        async with app.router.lifespan_context(app), _account_client(app) as first:
            await _register_account(first, username)
            try:
                async with _account_client(app) as second:
                    first_login = await _login_account(first, username)
                    second_login = await _login_account(second, username)
                    first_headers = {"X-CSRF-Token": first_login["csrfToken"]}
                    second_headers = {"X-CSRF-Token": second_login["csrfToken"]}
                    wrong_csrf = await first.patch(
                        "/api/users/me",
                        json={"revision": 1, "nickname": "无效请求"},
                        headers=second_headers,
                    )
                    assert wrong_csrf.status_code == 403
                    assert wrong_csrf.json()["error"]["code"] == "CSRF_INVALID"

                    responses = await asyncio.gather(
                        first.patch(
                            "/api/users/me",
                            json={"revision": 1, "nickname": "设备一"},
                            headers=first_headers,
                        ),
                        second.patch(
                            "/api/users/me",
                            json={"revision": 1, "nickname": "设备二"},
                            headers=second_headers,
                        ),
                    )
                    success, conflict = sorted(responses, key=lambda response: response.status_code)
                    assert (success.status_code, conflict.status_code) == (200, 409)
                    assert success.json()["revision"] == 2
                    assert conflict.json()["error"]["code"] == "VERSION_CONFLICT"
                    assert conflict.json()["error"]["details"] == {
                        "expectedRevision": 1,
                        "currentRevision": 2,
                    }
                    no_change = await first.patch(
                        "/api/users/me", json={"revision": 2}, headers=first_headers
                    )
                    assert no_change.status_code == 200
                    assert no_change.json() == success.json()
                    me = await second.get("/api/users/me")
                    assert me.json()["user"] == success.json()
                    async with app.state.runtime.engine.connect() as connection:
                        input_revision = await connection.scalar(
                            text("SELECT input_revision FROM users WHERE username = :username"),
                            {"username": username},
                        )
                    assert input_revision == 1
            finally:
                await _delete_test_account(app, username)

    asyncio.run(exercise())


async def _change_account_password(client, csrf_token):
    return await client.put(
        "/api/users/me/password",
        json={
            "currentPassword": _ACCOUNT_PASSWORD,
            "newPassword": _NEW_ACCOUNT_PASSWORD,
            "confirmPassword": _NEW_ACCOUNT_PASSWORD,
        },
        headers={"X-CSRF-Token": csrf_token},
    )


def test_change_password_revokes_all_sessions_and_replaces_the_credentials(database_url):
    username = f"passwd{uuid4().hex[:20]}"
    other_username = f"other{uuid4().hex[:20]}"
    app = create_app(Settings(app_env="test", database_url=database_url))

    async def exercise():
        async with (
            app.router.lifespan_context(app),
            _account_client(app) as first,
            _account_client(app) as second,
            _account_client(app) as other_account,
        ):
            await _register_account(first, username)
            try:
                await _register_account(other_account, other_username)
                first_login = await _login_account(first, username)
                await _login_account(second, username)
                await _login_account(other_account, other_username)
                old_tokens = [first.cookies["ep_session"], second.cookies["ep_session"]]

                changed = await _change_account_password(first, first_login["csrfToken"])
                assert changed.status_code == 204
                assert changed.content == b""
                assert "Max-Age=0" in changed.headers["Set-Cookie"]
                for token in old_tokens:
                    stale = await first.get(
                        "/api/users/me", headers={"Cookie": f"ep_session={token}"}
                    )
                    assert stale.status_code == 401
                    assert stale.json()["error"]["code"] == "UNAUTHENTICATED"
                other_profile = await other_account.get("/api/users/me")
                assert other_profile.status_code == 200
                assert other_profile.json()["user"]["username"] == other_username

                old_login = await first.post(
                    "/api/sessions", json={"username": username, "password": _ACCOUNT_PASSWORD}
                )
                assert old_login.status_code == 401
                assert old_login.json()["error"]["code"] == "INVALID_CREDENTIALS"
                new_login = await _login_account(first, username, _NEW_ACCOUNT_PASSWORD)
                assert new_login["user"]["revision"] == 2
                assert first.cookies["ep_session"] not in old_tokens
            finally:
                await _delete_test_account(app, username)
                await _delete_test_account(app, other_username)

    asyncio.run(exercise())


def test_change_password_blocks_a_login_verified_with_the_old_hash(database_url):
    username = f"race{uuid4().hex[:20]}"
    app = create_app(Settings(app_env="test", database_url=database_url))

    async def exercise():
        async with (
            app.router.lifespan_context(app),
            _account_client(app) as active,
            _account_client(app) as pending,
        ):
            await _register_account(active, username)
            try:
                signed_in = await _login_account(active, username)
                real_login = app.state.runtime.login
                old_password_verified = asyncio.Event()
                allow_issuance = asyncio.Event()

                class PausedPasswordVerifier:
                    async def verify(self, password, password_hash):
                        verified = await real_login.passwords.verify(password, password_hash)
                        if verified:
                            old_password_verified.set()
                            await allow_issuance.wait()
                        return verified

                paused_login = LoginService(
                    real_login.users, PausedPasswordVerifier(), real_login.sessions
                )
                app.dependency_overrides[get_login_service] = lambda: paused_login
                async with asyncio.TaskGroup() as requests:
                    stale_login = requests.create_task(
                        pending.post(
                            "/api/sessions",
                            json={"username": username, "password": _ACCOUNT_PASSWORD},
                        )
                    )
                    try:
                        await asyncio.wait_for(old_password_verified.wait(), timeout=10)
                        changed = await _change_account_password(active, signed_in["csrfToken"])
                        assert changed.status_code == 204
                    finally:
                        allow_issuance.set()

                response = stale_login.result()
                assert response.status_code == 401
                assert response.json()["error"]["code"] == "INVALID_CREDENTIALS"
                assert "Set-Cookie" not in response.headers
                await _login_account(pending, username, _NEW_ACCOUNT_PASSWORD)
            finally:
                await _delete_test_account(app, username)

    asyncio.run(exercise())
