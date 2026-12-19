from datetime import UTC, datetime
from hashlib import sha256

import pytest
from fastapi.testclient import TestClient

from app.application.schemas.api.generated import ConsentCreateRequest, ConsentList, ModelConsent
from app.application.services.model_consents import ModelConsentService
from app.config import Settings
from app.domain.contract_types import ConsentPurpose, ConsentStatus
from app.entrypoints.api.dependencies import get_model_consent_service
from app.entrypoints.api.main import create_app

ORIGIN = "https://consents.example"
SESSION_TOKEN = "a" * 43
SESSION_HASH = sha256(SESSION_TOKEN.encode("ascii")).digest()
CSRF_TOKEN = "test_csrf"
CONSENTS = "/api/model-consents"
PAYLOAD = {
    "purpose": "material_processing",
    "courseIds": ["course_01"],
    "dataCategories": ["course_text", "source_metadata"],
    "idempotencyKey": "key",
}


class RecordingConsents:
    def __init__(self) -> None:
        self.creates: list[tuple[bytes, str | None, ConsentCreateRequest, bytes]] = []
        self.reads: list[tuple[bytes, ConsentStatus | None, int, int]] = []
        self.revocations: list[tuple[bytes, str | None, str]] = []

    async def create_consent(
        self,
        token_hash: bytes,
        csrf_token: str | None,
        payload: ConsentCreateRequest,
        request_hash: bytes,
    ) -> ModelConsent:
        self.creates.append((token_hash, csrf_token, payload, request_hash))
        return ModelConsent(
            id="consent_01",
            purpose=payload.purpose,
            course_ids=payload.course_ids,
            data_categories=payload.data_categories,
            status="active",
            created_at=datetime(2026, 12, 8, tzinfo=UTC),
            expires_at=datetime(2026, 12, 9, tzinfo=UTC),
        )

    async def list_consents(
        self, token_hash: bytes, status: ConsentStatus | None, limit: int, offset: int
    ) -> ConsentList:
        self.reads.append((token_hash, status, limit, offset))
        return ConsentList(items=[], total=0)

    async def revoke_consent(
        self,
        token_hash: bytes,
        csrf_token: str | None,
        consent_id: str,
        purpose: ConsentPurpose | None = None,
    ) -> None:
        self.revocations.append((token_hash, csrf_token, consent_id))


@pytest.fixture
def consent_client():
    repo = RecordingConsents()
    service = ModelConsentService(repo)
    app = create_app(Settings(app_env="test"))
    app.dependency_overrides[get_model_consent_service] = lambda: service
    with TestClient(
        app,
        base_url=ORIGIN,
        cookies={"ep_session": SESSION_TOKEN},
        headers={"Origin": ORIGIN, "X-CSRF-Token": CSRF_TOKEN},
    ) as client:
        yield client, repo


def test_create_normalizes_scope_and_default_expiry_for_idempotency(consent_client):
    client, repo = consent_client
    payload = {
        **PAYLOAD,
        "purpose": "plan_generation",
        "courseIds": ["course_02", "course_01"],
        "dataCategories": [
            "knowledge_summary",
            "mastery_summary",
            "exam_schedule",
            "availability",
            "task_progress",
        ],
    }
    created = client.post(CONSENTS, json=payload)
    reordered = client.post(
        CONSENTS,
        json={
            **payload,
            "courseIds": payload["courseIds"][::-1],
            "dataCategories": payload["dataCategories"][::-1],
            "expiresInSeconds": 86400,
        },
    )
    assert created.status_code == reordered.status_code == 201
    assert created.headers["Cache-Control"] == "no-store"
    assert created.json() == reordered.json()
    assert created.json()["courseIds"] == ["course_01", "course_02"]
    assert created.json()["dataCategories"] == payload["dataCategories"]
    assert created.json()["status"] == "active"
    assert created.json()["createdAt"] == "2026-12-08T00:00:00Z"
    token_hash, csrf_token, normalized, request_hash = repo.creates[0]
    assert (token_hash, csrf_token) == (SESSION_HASH, CSRF_TOKEN)
    assert normalized.expires_in_seconds == 86400
    assert request_hash == repo.creates[1][3]


@pytest.mark.parametrize(
    "overrides",
    [
        {"courseIds": []},
        {"courseIds": ["course_01", "course_01"]},
        {"courseIds": ["course_01", "course_02"]},
        {"dataCategories": ["course_text", "mastery_summary"]},
        {"dataCategories": ["course_text", "course_text", "source_metadata"]},
        {"expiresInSeconds": -1},
        {"purpose": "ai_learning_v1", "courseIds": [], "expiresInSeconds": -1},
        {"purpose": "ai_learning_v1", "courseIds": []},
        {"expiresInSeconds": 59},
        {"expiresInSeconds": 86401},
        {"expiresInSeconds": "60"},
        {"idempotencyKey": "bad\x00key"},
        {"userId": "another_user"},
    ],
)
def test_create_rejects_invalid_payloads_before_persistence(consent_client, overrides):
    client, repo = consent_client
    response = client.post(CONSENTS, json={**PAYLOAD, **overrides})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "INVALID_INPUT"
    assert not repo.creates


def test_list_sends_status_and_pagination_to_the_repository(consent_client):
    client, repo = consent_client
    default = client.get(CONSENTS)
    filtered = client.get(CONSENTS, params={"status": "expired", "limit": 2, "offset": 5})

    assert filtered.status_code == default.status_code == 200
    assert filtered.headers["Cache-Control"] == "no-store"
    assert filtered.json() == {"items": [], "total": 0}
    assert repo.reads == [(SESSION_HASH, None, 50, 0), (SESSION_HASH, "expired", 2, 5)]


@pytest.mark.parametrize("params", [{"status": "unknown"}, {"limit": 0}, {"offset": -1}])
def test_list_rejects_invalid_queries(consent_client, params):
    client, repo = consent_client
    assert client.get(CONSENTS, params=params).status_code == 422
    assert not repo.reads


def test_revoke_accepts_a_bodyless_request_and_responds_without_content(consent_client):
    client, repo = consent_client
    response = client.delete(f"{CONSENTS}/consent_01")

    assert response.status_code == 204
    assert response.content == b""
    assert repo.revocations == [(SESSION_HASH, CSRF_TOKEN, "consent_01")]


def test_model_consent_routes_require_a_session_and_same_origin_for_writes(consent_client):
    client, repo = consent_client
    cross_origin = {"Origin": "https://another.example"}
    assert client.post(CONSENTS, json=PAYLOAD, headers=cross_origin).status_code == 403
    assert client.delete(f"{CONSENTS}/consent_01", headers=cross_origin).status_code == 403

    client.cookies.clear()
    assert client.post(CONSENTS, json=PAYLOAD).status_code == 401
    assert client.get(CONSENTS).status_code == 401
    assert client.delete(f"{CONSENTS}/consent_01").status_code == 401
    assert not (repo.creates or repo.reads or repo.revocations)
