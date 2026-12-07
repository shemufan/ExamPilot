from base64 import urlsafe_b64decode
from hashlib import sha256
from http.cookies import SimpleCookie

import pytest
from fastapi.testclient import TestClient

from app.application.ports.accounts import AccountCredentials
from app.application.ports.sessions import NewSession
from app.application.schemas.api.generated import User
from app.application.services.accounts_courses.login import LoginService
from app.config import Settings
from app.entrypoints.api.dependencies import get_login_service
from app.entrypoints.api.main import create_app

PASSWORD = " ExamplePass123! "
USER = User(id="user_01", username="student01", nickname="同学", revision=1)
PAYLOAD = {"username": " Student01 ", "password": PASSWORD}


class KnownAccount:
    async def find_by_username(self, username: str) -> AccountCredentials | None:
        if username == USER.username:
            return AccountCredentials(user=USER, password_hash="stored-hash")
        return None


class RecordingPasswordVerifier:
    def __init__(self) -> None:
        self.checked_hashes: list[str | None] = []

    async def verify(self, password: str, password_hash: str | None) -> bool:
        self.checked_hashes.append(password_hash)
        return password == PASSWORD and password_hash == "stored-hash"


class RecordingSessions:
    def __init__(self) -> None:
        self.precheck_delay: int | None = None
        self.final_delay: int | None = None
        self.attempts: list[tuple[str, str, NewSession | None]] = []

    async def retry_after(self, username: str, client_ip: str) -> int | None:
        return self.precheck_delay

    async def finish_attempt(
        self, username: str, client_ip: str, session: NewSession | None
    ) -> int | None:
        if self.final_delay is None:
            self.attempts.append((username, client_ip, session))
        return self.final_delay


def make_client(origin, *, app_env="development"):
    sessions = RecordingSessions()
    passwords = RecordingPasswordVerifier()
    service = LoginService(KnownAccount(), passwords, sessions)
    app = create_app(Settings(app_env=app_env))
    app.dependency_overrides[get_login_service] = lambda: service
    client = TestClient(app, base_url=origin, client=("::ffff:192.0.2.4", 50123))
    return client, sessions, passwords


@pytest.mark.parametrize(
    ("origin", "app_env", "secure"),
    [
        ("http://localhost:5173", "development", False),
        ("https://localhost:5173", "development", True),
        ("https://exampilot.example", "production", True),
    ],
)
def test_login_sets_cookie_and_saves_the_session_digest(origin, app_env, secure):
    client, sessions, _ = make_client(origin, app_env=app_env)
    with client:
        response = client.post(
            "/api/sessions",
            json=PAYLOAD,
            headers={"Origin": origin, "X-Forwarded-For": "203.0.113.1"},
        )
    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "no-store"
    cookie = SimpleCookie(response.headers["Set-Cookie"])["ep_session"]
    assert cookie["httponly"]
    assert bool(cookie["secure"]) == secure
    assert cookie["samesite"] == "lax"
    assert cookie["path"] == "/api"
    assert cookie["max-age"] == "86400"
    assert len(urlsafe_b64decode(cookie.value + "=")) == 32
    assert cookie.value not in response.text
    [(username, client_ip, session)] = sessions.attempts
    assert (username, client_ip) == ("student01", "192.0.2.4")
    assert session is not None
    assert session.user_id == USER.id
    assert session.token_hash == sha256(cookie.value.encode("ascii")).digest()
    assert response.json() == {
        "user": USER.model_dump(),
        "csrfToken": session.csrf_token,
        "idleTimeoutSeconds": 1800,
        "absoluteTimeoutSeconds": 86400,
    }


def test_login_uses_the_same_error_for_wrong_password_and_unknown_username():
    origin = "http://localhost"
    client, sessions, passwords = make_client(origin)
    with client:
        wrong_password = client.post(
            "/api/sessions",
            json={**PAYLOAD, "password": "Incorrect123!"},
            headers={"Origin": origin},
        )
        unknown_username = client.post(
            "/api/sessions", json={**PAYLOAD, "username": "unknown"}, headers={"Origin": origin}
        )
    for response in (wrong_password, unknown_username):
        assert response.status_code == 401
        assert "Set-Cookie" not in response.headers
        assert response.json()["error"] == {
            "code": "INVALID_CREDENTIALS",
            "message": "用户名或密码错误。",
            "retryable": False,
            "details": {},
            "requestId": response.headers["X-Request-Id"],
        }
    assert passwords.checked_hashes == ["stored-hash", None]
    assert sessions.attempts == [("student01", "192.0.2.4", None), ("unknown", "192.0.2.4", None)]


@pytest.mark.parametrize("limit_stage", ["precheck_delay", "final_delay"])
def test_login_reports_retry_after_without_issuing_a_cookie(limit_stage):
    origin = "http://localhost"
    client, sessions, passwords = make_client(origin)
    setattr(sessions, limit_stage, 12)
    with client:
        response = client.post("/api/sessions", json=PAYLOAD, headers={"Origin": origin})
    assert response.status_code == 429
    assert response.headers["Retry-After"] == "12"
    assert response.json()["error"]["code"] == "RATE_LIMITED"
    assert "Set-Cookie" not in response.headers
    assert not sessions.attempts
    assert passwords.checked_hashes == (["stored-hash"] if limit_stage == "final_delay" else [])


def test_login_rejects_a_cross_origin_request_before_checking_the_password():
    client, sessions, passwords = make_client("https://exampilot.example")
    with client:
        response = client.post(
            "/api/sessions", json=PAYLOAD, headers={"Origin": "https://other.example"}
        )
    assert response.status_code == 403
    assert not sessions.attempts
    assert not passwords.checked_hashes


@pytest.mark.parametrize(
    ("origin", "app_env"),
    [
        ("http://exampilot.example", "development"),
        ("http://localhost:5173", "production"),
    ],
)
def test_login_requires_https_outside_local_http_development(origin, app_env):
    client, sessions, passwords = make_client(origin, app_env=app_env)
    with client:
        response = client.post("/api/sessions", json=PAYLOAD, headers={"Origin": origin})
    assert response.status_code == 403
    assert "Set-Cookie" not in response.headers
    assert not sessions.attempts
    assert not passwords.checked_hashes
