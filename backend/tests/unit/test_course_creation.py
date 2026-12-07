from datetime import UTC, datetime
from hashlib import sha256

import pytest
from fastapi.testclient import TestClient

from app.application.schemas.api.generated import Course, CourseCreateRequest
from app.application.services.accounts_courses.course_creation import CourseCreationService
from app.config import Settings
from app.entrypoints.api.dependencies import get_course_creation_service
from app.entrypoints.api.main import create_app

ORIGIN = "https://courses.example"
SESSION_TOKEN = "a" * 43
SESSION_HASH = sha256(SESSION_TOKEN.encode("ascii")).digest()
CSRF_TOKEN = "test_csrf"
PAYLOAD = {"name": " 数据结构 ", "examAt": "2026-12-19T09:00:00+08:00", "idempotencyKey": "key"}


class RecordingCourses:
    def __init__(self) -> None:
        self.requests: list[tuple[bytes, str | None, CourseCreateRequest, bytes]] = []

    async def create_course(
        self,
        token_hash: bytes,
        csrf_token: str | None,
        payload: CourseCreateRequest,
        request_hash: bytes,
    ) -> Course:
        self.requests.append((token_hash, csrf_token, payload, request_hash))
        return Course(
            id="course_01",
            name=payload.name,
            description=payload.description,
            exam_at=payload.exam_at,
            priority=payload.priority,
            revision=1,
            diagnostic_decision="undecided",
        )


@pytest.fixture
def course_client():
    repository = RecordingCourses()
    app = create_app(Settings(app_env="test"))
    service = CourseCreationService(repository)
    app.dependency_overrides[get_course_creation_service] = lambda: service
    with TestClient(
        app,
        base_url=ORIGIN,
        cookies={"ep_session": SESSION_TOKEN},
        headers={"Origin": ORIGIN, "X-CSRF-Token": CSRF_TOKEN},
    ) as client:
        yield client, repository


def test_course_creation_validates_and_normalizes_the_http_request(course_client):
    client, repository = course_client
    response = client.post("/api/courses", json=PAYLOAD)
    same_values = client.post(
        "/api/courses",
        json={**PAYLOAD, "name": "数据结构", "examAt": "2026-12-19T01:00:00Z", "priority": 3},
    )

    assert response.status_code == same_values.status_code == 201
    assert response.headers["Cache-Control"] == "no-store"
    assert (
        response.json()
        == same_values.json()
        == {
            "id": "course_01",
            "name": "数据结构",
            "description": "",
            "examAt": "2026-12-19T01:00:00Z",
            "priority": 3,
            "revision": 1,
            "diagnosticDecision": "undecided",
        }
    )
    token_hash, csrf_token, payload, request_hash = repository.requests[0]
    assert (token_hash, csrf_token) == (SESSION_HASH, CSRF_TOKEN)
    assert payload.exam_at == datetime(2026, 12, 19, 1, tzinfo=UTC)
    assert request_hash == repository.requests[1][3]


def test_course_creation_accepts_an_explicitly_unset_exam_date(course_client):
    client, _ = course_client
    response = client.post("/api/courses", json={**PAYLOAD, "examAt": None})
    assert response.status_code == 201
    assert response.json()["examAt"] is None


@pytest.mark.parametrize(
    "overrides",
    [
        {"examAt": "2026-12-19T09:00:00"},
        {"examAt": "2026-12-19T09:00:30+08:00"},
        {"examAt": "2026-12-19T09:00:00+07:60"},
        {"examAt": "0001-01-01T00:00:00+01:00"},
        {"examAt": 1797642000},
        {"priority": "3"},
        {"name": " \t "},
        {"description": "bad\x00description"},
        {"idempotencyKey": "bad\x00key"},
        {"userId": "another_user"},
    ],
)
def test_course_creation_rejects_invalid_inputs(course_client, overrides):
    client, repository = course_client
    response = client.post("/api/courses", json={**PAYLOAD, **overrides})

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "INVALID_INPUT"
    assert not repository.requests


def test_course_creation_requires_a_session_and_same_origin(course_client):
    client, repository = course_client
    cross_origin = client.post(
        "/api/courses", json=PAYLOAD, headers={"Origin": "https://another.example"}
    )
    client.cookies.clear()
    no_session = client.post("/api/courses", json=PAYLOAD)

    assert (cross_origin.status_code, no_session.status_code) == (403, 401)
    assert not repository.requests
