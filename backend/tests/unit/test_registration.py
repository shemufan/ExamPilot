from collections.abc import Iterator
from uuid import UUID

import pytest
from argon2 import PasswordHasher
from fastapi.testclient import TestClient

from app.application.schemas.api.generated import User
from app.application.services.accounts_courses.registration import RegistrationService
from app.entrypoints.api.dependencies import get_registration_service
from app.entrypoints.api.main import create_app
from app.infrastructure.passwords import Argon2PasswordHasher

ORIGIN = {"Origin": "http://testserver"}
PAYLOAD = {
    "username": " Student01 ",
    "password": " ExamplePass123! ",
    "confirmPassword": " ExamplePass123! ",
    "nickname": " 同学 ",
}


class InMemoryUsers:
    def __init__(self) -> None:
        self.passwords: dict[str, str] = {}

    async def create(self, user: User, password_hash: str) -> bool:
        if user.username in self.passwords:
            return False
        self.passwords[user.username] = password_hash
        return True


@pytest.fixture
def registration_client() -> Iterator[tuple[TestClient, InMemoryUsers]]:
    users = InMemoryUsers()
    app = create_app()
    service = RegistrationService(users, Argon2PasswordHasher())
    app.dependency_overrides[get_registration_service] = lambda: service
    with TestClient(app) as client:
        yield client, users


def test_register_creates_account_and_hashes_the_original_password(registration_client):
    client, users = registration_client
    response = client.post(
        "/api/users",
        json=PAYLOAD,
        headers={**ORIGIN, "Content-Type": "application/json; charset=utf-8"},
    )
    assert response.status_code == 201
    data = response.json()
    assert UUID(data["id"]).version == 4
    assert data == {
        "id": data["id"],
        "username": "student01",
        "nickname": "同学",
        "revision": 1,
    }
    assert "Set-Cookie" not in response.headers
    assert response.headers["X-Request-Id"]
    password_hash = users.passwords["student01"]
    assert password_hash.startswith("$argon2id$")
    assert PasswordHasher().verify(password_hash, PAYLOAD["password"])


def test_register_rejects_duplicate_username(registration_client):
    client, users = registration_client
    assert client.post("/api/users", json=PAYLOAD, headers=ORIGIN).status_code == 201
    password_hash = users.passwords["student01"]
    response = client.post("/api/users", json={**PAYLOAD, "username": "sTUDENT01"}, headers=ORIGIN)
    assert response.status_code == 409
    error = response.json()["error"]
    assert error["code"] == "USERNAME_TAKEN"
    assert error["requestId"] == response.headers["X-Request-Id"]
    assert users.passwords == {"student01": password_hash}


@pytest.mark.parametrize(
    "overrides",
    [
        {"confirmPassword": "different123!"},
        {"nickname": " "},
        {"nickname": "同学\x00"},
        {"username": "学号01"},
        {"unexpectedField": "extra"},
    ],
)
def test_register_rejects_invalid_input_without_writing(registration_client, overrides):
    client, users = registration_client
    response = client.post("/api/users", json={**PAYLOAD, **overrides}, headers=ORIGIN)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "INVALID_INPUT"
    assert not users.passwords


@pytest.mark.parametrize(
    ("headers", "expected_status", "expected_error"),
    [
        ({}, 403, "FORBIDDEN"),
        ({"Origin": "http://other.example"}, 403, "FORBIDDEN"),
        ({"Origin": "http://testserver:5173"}, 403, "FORBIDDEN"),
        ({**ORIGIN, "Content-Type": "text/plain"}, 400, "BAD_REQUEST"),
    ],
)
def test_register_checks_origin_and_content_type(
    registration_client, headers, expected_status, expected_error
):
    client, users = registration_client
    response = client.post("/api/users", json=PAYLOAD, headers=headers)
    assert response.status_code == expected_status
    assert response.json()["error"]["code"] == expected_error
    assert not users.passwords
