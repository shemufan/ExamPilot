from hashlib import sha256

import pytest
from fastapi.testclient import TestClient

from app.application.schemas.api.generated import DeleteCounts, DeleteResponse, PlanImpact
from app.application.services.accounts_courses.course_delete import CourseDeleteService
from app.config import Settings
from app.entrypoints.api.dependencies import get_course_delete_service
from app.entrypoints.api.main import create_app

ORIGIN = "https://courses.example"
SESSION_TOKEN = "a" * 43
CSRF_TOKEN = "test_csrf"
DELETE_TOKEN = "test-delete-token"
COURSE_PATH = "/api/courses/course_01"
HEADERS = {"X-Delete-Token": DELETE_TOKEN, "Idempotency-Key": "delete_once"}
RESULT = DeleteResponse(
    resource_type="course",
    resource_id="course_01",
    deleted=True,
    counts=DeleteCounts(
        materials=0, knowledge_points=0, assessments=0, submissions=0, affected_tasks=0
    ),
    input_revision=3,
    plan_impact=PlanImpact(review_suggested=False, affected_task_keys=[], reasons=[]),
)


class RecordingCourseDeletes:
    def __init__(self) -> None:
        self.requests: list[tuple[bytes, str | None, str, str, str, bytes]] = []

    async def delete_course(
        self,
        token_hash: bytes,
        csrf_token: str | None,
        course_id: str,
        delete_token: str,
        idempotency_key: str,
        request_hash: bytes,
    ) -> DeleteResponse:
        self.requests.append(
            (token_hash, csrf_token, course_id, delete_token, idempotency_key, request_hash)
        )
        return RESULT


@pytest.fixture
def course_client():
    repository = RecordingCourseDeletes()
    app = create_app(Settings(app_env="test"))
    service = CourseDeleteService(repository)
    app.dependency_overrides[get_course_delete_service] = lambda: service
    with TestClient(
        app,
        base_url=ORIGIN,
        cookies={"ep_session": SESSION_TOKEN},
        headers={"Origin": ORIGIN, "X-CSRF-Token": CSRF_TOKEN},
    ) as client:
        yield client, repository


def test_course_delete_reads_headers_without_a_json_body(course_client):
    client, repository = course_client
    response = client.delete(COURSE_PATH, headers=HEADERS)

    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "no-store"
    assert response.json() == RESULT.model_dump(mode="json")
    assert repository.requests == [
        (
            sha256(SESSION_TOKEN.encode("ascii")).digest(),
            CSRF_TOKEN,
            "course_01",
            DELETE_TOKEN,
            "delete_once",
            sha256(DELETE_TOKEN.encode("utf-8")).digest(),
        )
    ]


@pytest.mark.parametrize(
    "headers",
    [
        {"Idempotency-Key": "delete_once"},
        {"X-Delete-Token": DELETE_TOKEN},
        {**HEADERS, "Idempotency-Key": "a" * 129},
        {**HEADERS, "X-Delete-Token": "a" * 2001},
    ],
)
def test_course_delete_rejects_missing_or_invalid_required_headers(course_client, headers):
    client, repository = course_client
    response = client.delete(COURSE_PATH, headers=headers)

    assert response.status_code == 422
    assert not repository.requests


def test_course_delete_rejects_duplicate_headers_and_cross_origin_requests(course_client):
    client, repository = course_client
    duplicate = client.delete(
        COURSE_PATH, headers=[*HEADERS.items(), ("X-Delete-Token", "duplicate")]
    )
    cross_origin = client.delete(
        COURSE_PATH, headers={**HEADERS, "Origin": "https://other.example"}
    )

    assert duplicate.status_code == 400
    assert cross_origin.status_code == 403
    assert not repository.requests
