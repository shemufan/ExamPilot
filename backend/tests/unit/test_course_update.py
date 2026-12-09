from datetime import UTC, datetime
from hashlib import sha256

import pytest
from fastapi.testclient import TestClient

from app.application.schemas.api.generated import (
    Course,
    CourseMutationResponse,
    CoursePatchRequest,
    DiagnosticDecisionRequest,
    DiagnosticDecisionResponse,
    PlanImpact,
)
from app.application.services.accounts_courses.course_update import CourseUpdateService
from app.config import Settings
from app.entrypoints.api.dependencies import get_course_update_service
from app.entrypoints.api.main import create_app

ORIGIN = "https://courses.example"
SESSION_TOKEN = "a" * 43
CSRF_TOKEN = "test_csrf"
COURSE_PATH = "/api/courses/course_01"
EXAM_TIME = datetime(2026, 12, 19, 1, tzinfo=UTC)
COURSE = Course(
    id="course_01",
    name="操作系统",
    description="",
    exam_at=EXAM_TIME,
    priority=3,
    revision=2,
    diagnostic_decision="undecided",
)


class RecordingCourseUpdates:
    def __init__(self) -> None:
        self.requests: list[tuple[bytes, str | None, str, CoursePatchRequest]] = []
        self.decisions: list[tuple[bytes, str | None, str, DiagnosticDecisionRequest]] = []

    async def update_diagnostic_decision(
        self,
        token_hash: bytes,
        csrf_token: str | None,
        course_id: str,
        payload: DiagnosticDecisionRequest,
    ) -> DiagnosticDecisionResponse:
        self.decisions.append((token_hash, csrf_token, course_id, payload))
        return DiagnosticDecisionResponse(
            course_id=course_id,
            diagnostic_decision=payload.decision,
            revision=payload.revision + 1,
        )

    async def update_course(
        self,
        token_hash: bytes,
        csrf_token: str | None,
        course_id: str,
        payload: CoursePatchRequest,
    ) -> CourseMutationResponse:
        self.requests.append((token_hash, csrf_token, course_id, payload))
        edited_scope = "included_knowledge_point_ids" in payload.model_fields_set
        return CourseMutationResponse(
            course=COURSE,
            input_revision=3,
            plan_impact=PlanImpact(
                review_suggested=edited_scope,
                affected_task_keys=["task_01"] if edited_scope else [],
                reasons=["PLANNING_INPUT_CHANGED"] if edited_scope else [],
            ),
        )


@pytest.fixture
def course_client():
    repository = RecordingCourseUpdates()
    app = create_app(Settings(app_env="test"))
    service = CourseUpdateService(repository)
    app.dependency_overrides[get_course_update_service] = lambda: service
    with TestClient(
        app,
        base_url=ORIGIN,
        cookies={"ep_session": SESSION_TOKEN},
        headers={"Origin": ORIGIN, "X-CSRF-Token": CSRF_TOKEN},
    ) as client:
        yield client, repository


def test_course_update_passes_only_the_provided_fields_and_normalizes_exam_time(course_client):
    client, repository = course_client
    response = client.patch(
        COURSE_PATH, json={"revision": 1, "examAt": "2026-12-19T09:00:00+08:00"}
    )

    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "no-store"
    assert response.json() == {
        "course": COURSE.model_dump(mode="json"),
        "inputRevision": 3,
        "planImpact": {"reviewSuggested": False, "affectedTaskKeys": [], "reasons": []},
    }
    [(token_hash, csrf_token, course_id, payload)] = repository.requests
    assert (token_hash, csrf_token, course_id) == (
        sha256(SESSION_TOKEN.encode("ascii")).digest(),
        CSRF_TOKEN,
        COURSE.id,
    )
    assert payload.model_dump(by_alias=False) == {"revision": 1, "exam_at": EXAM_TIME}


def test_course_update_forwards_explicit_empty_scope_and_returns_plan_impact(course_client):
    client, repository = course_client
    response = client.patch(COURSE_PATH, json={"revision": 1, "includedKnowledgePointIds": []})
    assert response.status_code == 200
    assert response.json()["planImpact"] == {
        "reviewSuggested": True,
        "affectedTaskKeys": ["task_01"],
        "reasons": ["PLANNING_INPUT_CHANGED"],
    }
    assert repository.requests[0][3].included_knowledge_point_ids == []


@pytest.mark.parametrize(
    "fields",
    [
        {"examAt": "2026-12-19T09:00:00"},
        {"examAt": "2026-12-19T09:00:10+08:00"},
        {"examAt": "0001-01-01T00:00:00+01:00"},
        {"examAt": 1797642000},
        {"description": "bad\x00description"},
        {"name": None},
        {"priority": "4"},
        {"includedKnowledgePointIds": ["kp_01", "kp_01"]},
    ],
)
def test_course_update_rejects_invalid_payloads(course_client, fields):
    client, repository = course_client
    response = client.patch(COURSE_PATH, json={"revision": 1, **fields})

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "INVALID_INPUT"
    assert not repository.requests


def test_course_update_rejects_cross_origin_requests(course_client):
    client, repository = course_client
    response = client.patch(
        COURSE_PATH, json={"revision": 1}, headers={"Origin": "https://another.example"}
    )

    assert response.status_code == 403
    assert not repository.requests


def test_diagnostic_choice_only_accepts_user_decisions(course_client):
    client, repository = course_client
    path = f"{COURSE_PATH}/diagnostic-decision"
    blocked = client.put(path, json={"revision": 1, "decision": "completed"})
    assert blocked.status_code == 422
    assert not repository.decisions
    response = client.put(path, json={"revision": 1, "decision": "deferred"})
    assert response.status_code == 200
    assert response.json() == {
        "courseId": COURSE.id,
        "diagnosticDecision": "deferred",
        "revision": 2,
    }
    [(token_hash, csrf, course_id, payload)] = repository.decisions
    assert token_hash == sha256(SESSION_TOKEN.encode("ascii")).digest()
    assert (csrf, course_id, payload.decision) == (CSRF_TOKEN, COURSE.id, "deferred")
