import asyncio
from uuid import uuid4

import pytest
from test_database import _account_client, _delete_test_account, _login_account, _register_account
from test_database import database_url as isolated_database_url

from app.config import Settings
from app.entrypoints.api.main import create_app
from app.infrastructure.db.models.preferences import PreferencesRow
from app.infrastructure.db.models.user import UserRow

pytestmark = pytest.mark.integration
database_url = isolated_database_url

_PATH = "/api/preferences"
_DEFAULTS = {
    "revision": 0,
    "learningMode": "focus",
    "autoSprintDays": 3,
    "preferredTaskMinutes": 45,
    "theme": "light",
    "fontSize": 16,
}


def test_preferences_default_save_and_account_isolation(database_url):
    app = create_app(Settings(app_env="test", database_url=database_url))
    username, other_name = (f"prefs{uuid4().hex[:20]}" for _ in range(2))

    async def exercise():
        async with (
            app.router.lifespan_context(app),
            _account_client(app) as owner,
            _account_client(app) as other,
        ):
            try:
                assert (await owner.get(_PATH)).status_code == 401
                assert (await owner.put(_PATH, json=_DEFAULTS)).status_code == 401
                account = await _register_account(owner, username)
                await _register_account(other, other_name)
                login = await _login_account(owner, username)
                other_login = await _login_account(other, other_name)
                csrf = {"X-CSRF-Token": login["csrfToken"]}

                initial = await owner.get(_PATH)
                assert initial.status_code == 200, initial.text
                assert initial.headers["Cache-Control"] == "private, no-store"
                assert initial.json() == _DEFAULTS
                async with app.state.runtime.sessions() as database:
                    assert await database.get(PreferencesRow, account["id"]) is None
                    input_revision = (await database.get(UserRow, account["id"])).input_revision

                settings = _DEFAULTS | {
                    "learningMode": "fragment",
                    "autoSprintDays": 0,
                    "preferredTaskMinutes": 120,
                    "theme": "dark",
                    "fontSize": 24,
                }
                missing_csrf = await owner.put(_PATH, json=settings)
                assert missing_csrf.status_code == 403
                assert missing_csrf.json()["error"]["code"] == "CSRF_INVALID"
                foreign_csrf = await owner.put(
                    _PATH, json=settings, headers={"X-CSRF-Token": other_login["csrfToken"]}
                )
                assert foreign_csrf.status_code == 403
                foreign_origin = await owner.put(
                    _PATH, json=settings, headers=csrf | {"Origin": "https://elsewhere.example"}
                )
                assert foreign_origin.status_code == 403
                for invalid in (
                    {"learningMode": "unknown"},
                    {"autoSprintDays": -1},
                    {"autoSprintDays": 31},
                    {"preferredTaskMinutes": 14},
                    {"preferredTaskMinutes": 121},
                    {"theme": "blue"},
                    {"fontSize": 11},
                    {"fontSize": 25},
                    {"fontSize": "16"},
                    {"revision": True},
                    {"userId": account["id"]},
                ):
                    response = await owner.put(_PATH, json=settings | invalid, headers=csrf)
                    assert response.status_code == 422, response.text
                missing_theme = {name: value for name, value in settings.items() if name != "theme"}
                assert (await owner.put(_PATH, json=missing_theme, headers=csrf)).status_code == 422
                assert (await owner.get(_PATH)).json() == _DEFAULTS

                saved = await owner.put(_PATH, headers=csrf, json=settings)
                assert saved.status_code == 200, saved.text
                assert saved.headers["Cache-Control"] == "private, no-store"
                assert saved.json() == settings | {"revision": 1}
                assert (await other.get(_PATH)).json() == _DEFAULTS

                unchanged = await owner.put(_PATH, headers=csrf, json=saved.json())
                assert unchanged.status_code == 200, unchanged.text
                assert unchanged.json() == saved.json()

                switched = await owner.put(
                    _PATH, headers=csrf, json=saved.json() | {"learningMode": "sprint"}
                )
                assert switched.status_code == 200, switched.text
                assert switched.json() == saved.json() | {"revision": 2, "learningMode": "sprint"}
                assert switched.json()["theme"] == "dark"

                stale = await owner.put(_PATH, headers=csrf, json=saved.json())
                assert stale.status_code == 409, stale.text
                error = stale.json()["error"]
                assert error["code"] == "VERSION_CONFLICT"
                assert error["details"] == {"expectedRevision": 1, "currentRevision": 2}
                assert (await owner.get(_PATH)).json() == switched.json()
                async with app.state.runtime.sessions() as database:
                    user = await database.get(UserRow, account["id"])
                    assert user.input_revision == input_revision
            finally:
                await _delete_test_account(app, username)
                await _delete_test_account(app, other_name)

    asyncio.run(exercise())


def test_preferences_concurrent_saves_protect_first_and_existing_versions(database_url):
    app = create_app(Settings(app_env="test", database_url=database_url))
    username = f"prefs{uuid4().hex[:20]}"

    async def exercise():
        async with (
            app.router.lifespan_context(app),
            _account_client(app) as first,
            _account_client(app) as second,
        ):
            try:
                await _register_account(first, username)
                first_login = await _login_account(first, username)
                second_login = await _login_account(second, username)
                saved = _DEFAULTS
                for revision, font_size in enumerate((12, 15)):
                    responses = await asyncio.gather(
                        first.put(
                            _PATH,
                            headers={"X-CSRF-Token": first_login["csrfToken"]},
                            json=saved | {"fontSize": font_size},
                        ),
                        second.put(
                            _PATH,
                            headers={"X-CSRF-Token": second_login["csrfToken"]},
                            json=saved | {"fontSize": font_size + 1},
                        ),
                    )
                    successful, conflict = sorted(
                        responses, key=lambda response: response.status_code
                    )
                    assert successful.status_code == 200, successful.text
                    assert conflict.status_code == 409, conflict.text
                    assert conflict.json()["error"]["details"] == {
                        "expectedRevision": revision,
                        "currentRevision": revision + 1,
                    }
                    saved = successful.json()
                    assert saved["revision"] == revision + 1
                    assert saved["fontSize"] in {font_size, font_size + 1}
                    assert (await first.get(_PATH)).json() == saved
                    assert (await second.get(_PATH)).json() == saved
            finally:
                await _delete_test_account(app, username)

    asyncio.run(exercise())
