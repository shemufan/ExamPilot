from hashlib import sha256
from http.cookies import SimpleCookie

import pytest
from fastapi.testclient import TestClient

from app.application.schemas.api.generated import CurrentUserResponse, User
from app.application.services.accounts_courses.account_session import AccountSessionService
from app.config import Settings
from app.entrypoints.api.dependencies import get_account_session_service
from app.entrypoints.api.main import create_app

ORIGIN = "https://accounts.example"
SESSION_TOKEN = "a" * 43
SESSION_HASH = sha256(SESSION_TOKEN.encode("ascii")).digest()
CSRF_TOKEN = "test_csrf"
CURRENT_PASSWORD = " CurrentPass123! "
NEW_PASSWORD = " NewPass456! "
USER = User(id="user_01", username="student01", nickname="同学", revision=1)


class RecordingAccountSessions:
    def __init__(self) -> None:
        self.revoked: list[tuple[bytes, str | None]] = []
        self.read_tokens: list[bytes] = []
        self.nickname_updates: list[tuple[bytes, str | None, int, str | None]] = []
        self.password_updates: list[tuple[bytes, str | None, str, str]] = []

    async def revoke_session(self, token_hash: bytes, csrf_token: str | None) -> None:
        self.revoked.append((token_hash, csrf_token))

    async def get_current_user(self, token_hash: bytes) -> CurrentUserResponse:
        self.read_tokens.append(token_hash)
        return CurrentUserResponse(user=USER, csrf_token=CSRF_TOKEN)

    async def update_nickname(
        self,
        token_hash: bytes,
        csrf_token: str | None,
        expected_revision: int,
        nickname: str | None,
    ) -> User:
        self.nickname_updates.append((token_hash, csrf_token, expected_revision, nickname))
        if nickname is None:
            return USER
        return USER.model_copy(update={"nickname": nickname, "revision": expected_revision + 1})

    async def get_password_hash(self, token_hash: bytes, csrf_token: str | None) -> str:
        return "original-password-hash"

    async def change_password(
        self,
        token_hash: bytes,
        csrf_token: str | None,
        verified_password_hash: str,
        new_password_hash: str,
    ) -> None:
        self.password_updates.append(
            (token_hash, csrf_token, verified_password_hash, new_password_hash)
        )


class StubPasswords:
    async def verify(self, password: str, password_hash: str | None) -> bool:
        return (password, password_hash) == (CURRENT_PASSWORD, "original-password-hash")

    async def hash(self, password: str) -> str:
        assert password == NEW_PASSWORD
        return "replacement-password-hash"


def account_client(repository: RecordingAccountSessions) -> TestClient:
    app = create_app(Settings(app_env="test"))
    service = AccountSessionService(repository, StubPasswords())
    app.dependency_overrides[get_account_session_service] = lambda: service
    return TestClient(app, base_url=ORIGIN, cookies={"ep_session": SESSION_TOKEN})


def test_logout_passes_the_token_hash_and_clears_the_cookie():
    repository = RecordingAccountSessions()
    with account_client(repository) as client:
        response = client.delete(
            "/api/sessions/current", headers={"Origin": ORIGIN, "X-CSRF-Token": CSRF_TOKEN}
        )
    assert response.status_code == 204
    assert response.content == b""
    assert response.headers["Cache-Control"] == "no-store"
    cookie = SimpleCookie(response.headers["Set-Cookie"])["ep_session"]
    assert cookie.value == ""
    assert cookie["max-age"] == "0"
    assert cookie["path"] == "/api"
    assert cookie["secure"] and cookie["httponly"] and cookie["samesite"] == "lax"
    assert repository.revoked == [(SESSION_HASH, CSRF_TOKEN)]


def test_logout_rejects_cross_origin_before_revoking_a_session():
    repository = RecordingAccountSessions()
    with account_client(repository) as client:
        response = client.delete(
            "/api/sessions/current",
            headers={"Origin": "https://another.example", "X-CSRF-Token": CSRF_TOKEN},
        )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "FORBIDDEN"
    assert not repository.revoked


def test_logout_rejects_an_invalid_cookie():
    repository = RecordingAccountSessions()
    with account_client(repository) as client:
        response = client.delete(
            "/api/sessions/current", headers={"Origin": ORIGIN, "Cookie": "ep_session=invalid"}
        )
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "UNAUTHENTICATED"
    assert not repository.revoked


def test_current_user_returns_session_bound_profile_and_csrf():
    repository = RecordingAccountSessions()
    with account_client(repository) as client:
        response = client.get("/api/users/me")
    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "no-store"
    assert response.json() == {"user": USER.model_dump(), "csrfToken": CSRF_TOKEN}
    assert repository.read_tokens == [SESSION_HASH]


def test_current_user_requires_a_session_cookie():
    repository = RecordingAccountSessions()
    with account_client(repository) as client:
        client.cookies.clear()
        response = client.get("/api/users/me")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "UNAUTHENTICATED"
    assert not repository.read_tokens


def test_update_nickname_validates_input_and_passes_expected_revision():
    repository = RecordingAccountSessions()
    with account_client(repository) as client:
        response = client.patch(
            "/api/users/me",
            json={"revision": 1, "nickname": " 学习者 "},
            headers={"Origin": ORIGIN, "X-CSRF-Token": CSRF_TOKEN},
        )
    assert response.status_code == 200
    assert response.json()["nickname"] == "学习者"
    assert response.json()["revision"] == 2
    assert repository.nickname_updates == [(SESSION_HASH, CSRF_TOKEN, 1, "学习者")]


@pytest.mark.parametrize("fields", [{"username": "otheruser"}, {"nickname": "学习者\x00"}])
def test_update_nickname_rejects_unsupported_input(fields):
    repository = RecordingAccountSessions()
    with account_client(repository) as client:
        response = client.patch(
            "/api/users/me",
            json={"revision": 1, **fields},
            headers={"Origin": ORIGIN, "X-CSRF-Token": CSRF_TOKEN},
        )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "INVALID_INPUT"
    assert not repository.nickname_updates


def test_change_password_passes_only_password_hashes_to_the_repository():
    repository = RecordingAccountSessions()
    with account_client(repository) as client:
        response = client.put(
            "/api/users/me/password",
            json={
                "currentPassword": CURRENT_PASSWORD,
                "newPassword": NEW_PASSWORD,
                "confirmPassword": NEW_PASSWORD,
            },
            headers={"Origin": ORIGIN, "X-CSRF-Token": CSRF_TOKEN},
        )
    assert response.status_code == 204
    assert response.content == b""
    assert "Max-Age=0" in response.headers["Set-Cookie"]
    assert repository.password_updates == [
        (SESSION_HASH, CSRF_TOKEN, "original-password-hash", "replacement-password-hash")
    ]


@pytest.mark.parametrize(
    ("override", "status_code", "error_code"),
    [
        ({"confirmPassword": "Different123!"}, 422, "INVALID_INPUT"),
        ({"currentPassword": "Incorrect123!"}, 401, "INVALID_CREDENTIALS"),
    ],
)
def test_change_password_rejects_mismatches_without_changing_credentials(
    override, status_code, error_code
):
    repository = RecordingAccountSessions()
    payload = {
        "currentPassword": CURRENT_PASSWORD,
        "newPassword": NEW_PASSWORD,
        "confirmPassword": NEW_PASSWORD,
    }
    with account_client(repository) as client:
        response = client.put(
            "/api/users/me/password",
            json={**payload, **override},
            headers={"Origin": ORIGIN, "X-CSRF-Token": CSRF_TOKEN},
        )
    assert response.status_code == status_code
    assert response.json()["error"]["code"] == error_code
    assert "Set-Cookie" not in response.headers
    assert not repository.password_updates
