from datetime import UTC, datetime, timedelta
from hashlib import sha256

from fastapi.testclient import TestClient

from app.application.ports.courses import CourseDeletePreviewSnapshot
from app.application.services.accounts_courses.course_delete_preview import (
    CourseDeletePreviewService,
)
from app.config import Settings
from app.domain.delete_previews import (
    DELETE_PREVIEW_TTL,
    DeleteImpact,
    DeletePreviewClaims,
    DeletePreviewSigner,
)
from app.entrypoints.api.dependencies import get_course_delete_preview_service
from app.entrypoints.api.main import create_app

SESSION_TOKEN = "a" * 43
PATH = "/api/courses/course_01/delete-preview"
SIGNER = DeletePreviewSigner(b"test-only-course-preview-signer-key")
IMPACT = DeleteImpact(material_ids=("material_01",), affected_task_keys=("task_02", "task_01"))
SNAPSHOT = CourseDeletePreviewSnapshot("user_01", "course_01", 3, IMPACT)


class RecordingCoursePreviews:
    def __init__(self) -> None:
        self.requests: list[tuple[bytes, str]] = []

    async def get_delete_preview(
        self, token_hash: bytes, course_id: str
    ) -> CourseDeletePreviewSnapshot | None:
        self.requests.append((token_hash, course_id))
        return SNAPSHOT if course_id == SNAPSHOT.course_id else None


def test_delete_preview_signer_checks_the_payload_key_and_expiration():
    now = datetime(2026, 12, 7, 8, tzinfo=UTC)
    claims = DeletePreviewClaims(
        user_id=SNAPSHOT.user_id,
        resource_type="course",
        resource_id=SNAPSHOT.course_id,
        revision=SNAPSHOT.revision,
        impact_hash=IMPACT.fingerprint(),
        expires_at=now + DELETE_PREVIEW_TTL,
    )
    token = SIGNER.sign(claims)
    replacement = "A" if token[0] != "A" else "B"
    assert SIGNER.verify(token, claims.expires_at - timedelta(microseconds=1)) == claims
    assert SIGNER.verify(token, claims.expires_at) is None
    assert SIGNER.verify(replacement + token[1:], now) is None
    assert DeletePreviewSigner(b"a-different-test-only-signing-key").verify(token, now) is None


def test_delete_impact_fingerprint_uses_record_ids_independent_of_order():
    reordered = DeleteImpact(
        material_ids=IMPACT.material_ids, affected_task_keys=("task_01", "task_02")
    )
    different = DeleteImpact(
        material_ids=IMPACT.material_ids, affected_task_keys=("task_01", "task_03")
    )
    assert IMPACT.fingerprint() == reordered.fingerprint()
    assert IMPACT.fingerprint() != different.fingerprint()


def test_course_delete_preview_returns_signed_claims_and_impact():
    repository = RecordingCoursePreviews()
    app = create_app(Settings(app_env="test"))
    service = CourseDeletePreviewService(repository, SIGNER)
    app.dependency_overrides[get_course_delete_preview_service] = lambda: service

    with TestClient(app, base_url="https://courses.example") as client:
        client.cookies.set("ep_session", SESSION_TOKEN)
        earliest = datetime.now(UTC).replace(microsecond=0)
        response = client.get(PATH)
        latest = datetime.now(UTC).replace(microsecond=0)

    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "no-store"
    body = response.json()
    claims = SIGNER.verify(body["deleteToken"], latest)
    assert claims is not None
    assert claims.user_id == SNAPSHOT.user_id
    assert claims.revision == SNAPSHOT.revision
    assert claims.impact_hash == IMPACT.fingerprint()
    assert earliest + DELETE_PREVIEW_TTL <= claims.expires_at <= latest + DELETE_PREVIEW_TTL
    assert (body["resourceType"], body["resourceId"]) == (claims.resource_type, claims.resource_id)
    assert datetime.fromisoformat(body["expiresAt"]) == claims.expires_at
    assert body["counts"] == {
        "materials": 1,
        "knowledgePoints": 0,
        "assessments": 0,
        "submissions": 0,
        "affectedTasks": 2,
    }
    assert body["affectedTaskKeys"] == ["task_01", "task_02"]
    assert repository.requests == [(sha256(SESSION_TOKEN.encode("ascii")).digest(), "course_01")]


def test_course_delete_preview_requires_session_and_signing_configuration():
    repository = RecordingCoursePreviews()
    app = create_app(Settings(app_env="production"))
    service = CourseDeletePreviewService(repository, None)
    app.dependency_overrides[get_course_delete_preview_service] = lambda: service

    with TestClient(app, base_url="https://courses.example") as client:
        unauthenticated = client.get(PATH)
        client.cookies.set("ep_session", SESSION_TOKEN)
        unconfigured = client.get(PATH)

    assert unauthenticated.status_code == 401
    assert unconfigured.status_code == 503
    assert unconfigured.json()["error"]["code"] == "SERVICE_UNAVAILABLE"
    assert len(repository.requests) == 1
