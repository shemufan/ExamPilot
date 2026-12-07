from hashlib import sha256

import pytest
from fastapi.testclient import TestClient

from app.application.schemas.api.generated import Course
from app.application.services.accounts_courses.course_listing import CourseListingService
from app.config import Settings
from app.entrypoints.api.dependencies import get_course_listing_service
from app.entrypoints.api.main import create_app

SESSION_TOKEN = "a" * 43
COURSE = Course(
    id="course_01",
    name="操作系统",
    description="",
    exam_at=None,
    priority=3,
    revision=1,
    diagnostic_decision="undecided",
)


class RecordingCourseListing:
    def __init__(self, courses: list[Course]) -> None:
        self.courses = courses
        self.tokens: list[bytes] = []

    async def list_courses(self, token_hash: bytes) -> list[Course]:
        self.tokens.append(token_hash)
        return self.courses


@pytest.mark.parametrize("courses", [[], [COURSE]])
def test_course_listing_returns_the_items_and_total(courses):
    repository = RecordingCourseListing(courses)
    app = create_app(Settings(app_env="test"))
    app.dependency_overrides[get_course_listing_service] = lambda: CourseListingService(repository)

    with TestClient(app, base_url="https://courses.example") as client:
        client.cookies.set("ep_session", SESSION_TOKEN)
        response = client.get("/api/courses")

    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "no-store"
    assert response.json() == {
        "items": [course.model_dump(mode="json") for course in courses],
        "total": len(courses),
    }
    assert repository.tokens == [sha256(SESSION_TOKEN.encode("ascii")).digest()]


def test_course_listing_requires_an_authenticated_session():
    app = create_app(Settings(app_env="test"))
    with TestClient(app, base_url="https://courses.example") as client:
        response = client.get("/api/courses")

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "UNAUTHENTICATED"
