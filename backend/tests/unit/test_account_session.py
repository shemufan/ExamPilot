from hashlib import sha256
from http.cookies import SimpleCookie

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
USER = User(id="user_01", username="student01", nickname="同学", revision=1)


class RecordingAccountSessions:
    def __init__(self) -> None:
        self.revoked: list[tuple[bytes, str | None]] = []
        self.read_tokens: list[bytes] = []

    async def revoke_session(self, token_hash: bytes, csrf_token: str | None) -> None:
        self.revoked.append((token_hash, csrf_token))

    async def get_current_user(self, token_hash: bytes) -> CurrentUserResponse:
        self.read_tokens.append(token_hash)
        return CurrentUserResponse(user=USER, csrf_token=CSRF_TOKEN)


def account_client(repository: RecordingAccountSessions) -> TestClient:
    app = create_app(Settings(app_env="test"))
    service = AccountSessionService(repository)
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
