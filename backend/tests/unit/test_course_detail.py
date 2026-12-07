from hashlib import sha256

import pytest
from fastapi.testclient import TestClient

from app.application.schemas.api.generated import Course
from app.application.services.accounts_courses.course_detail import CourseDetailService
from app.config import Settings
from app.entrypoints.api.dependencies import get_course_detail_service
from app.entrypoints.api.main import create_app

SESSION_TOKEN = "a" * 43
COURSE = Course(
    id="course_01",
    name="操作系统",
    description="期末复习",
    exam_at=None,
    priority=3,
    revision=1,
    diagnostic_decision="undecided",
)


class RecordingCourseDetail:
    def __init__(self) -> None:
        self.requests: list[tuple[bytes, str]] = []

    async def get_course(self, token_hash: bytes, course_id: str) -> Course | None:
        self.requests.append((token_hash, course_id))
        if course_id == COURSE.id:
            return COURSE
        return None


@pytest.fixture
def course_client():
    repository = RecordingCourseDetail()
    app = create_app(Settings(app_env="test"))
    app.dependency_overrides[get_course_detail_service] = lambda: CourseDetailService(repository)
    with TestClient(app, base_url="https://courses.example") as client:
        client.cookies.set("ep_session", SESSION_TOKEN)
        yield client, repository


def test_course_detail_passes_the_path_id_and_session_to_the_service(course_client):
    client, repository = course_client
    response = client.get(f"/api/courses/{COURSE.id}")

    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "no-store"
    assert response.json() == COURSE.model_dump(mode="json")
    assert repository.requests == [(sha256(SESSION_TOKEN.encode("ascii")).digest(), COURSE.id)]


@pytest.mark.parametrize("invalid_id", ["course!", "a" * 81])
def test_course_detail_rejects_ids_outside_the_contract(course_client, invalid_id):
    client, repository = course_client
    response = client.get(f"/api/courses/{invalid_id}")

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "INVALID_INPUT"
    assert not repository.requests


def test_course_detail_requires_an_authenticated_session(course_client):
    client, repository = course_client
    client.cookies.clear()
    response = client.get(f"/api/courses/{COURSE.id}")

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "UNAUTHENTICATED"
    assert not repository.requests
