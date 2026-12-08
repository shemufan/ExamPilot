import asyncio
import os
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from uuid import uuid4

import pymupdf
import pytest
from test_database import (
    _account_client,
    _delete_test_account,
    _login_account,
    _register_account,
)

from app.application.errors import ContractError
from app.application.schemas.internal import WorkflowError, WorkflowFailed
from app.config import Settings
from app.entrypoints.api.main import create_app
from app.infrastructure.db.models.job import JobRow
from app.infrastructure.db.models.material_result import MaterialCheckpointRow
from app.infrastructure.db.repositories.material_jobs import PostgresMaterialJobs

pytestmark = pytest.mark.integration


@pytest.fixture
def database_url():
    url = os.getenv("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set TEST_DATABASE_URL to an isolated, migrated PostgreSQL database")
    return url


@asynccontextmanager
async def _setup(database_url, tmp_path):
    app = create_app(
        Settings(app_env="test", database_url=database_url, private_storage_path=tmp_path)
    )
    owner_name, other_name = (f"jobs{uuid4().hex[:20]}" for _ in range(2))
    async with (
        app.router.lifespan_context(app),
        _account_client(app) as owner,
        _account_client(app) as other,
    ):
        try:
            await _register_account(owner, owner_name)
            await _register_account(other, other_name)
            owner_login = await _login_account(owner, owner_name)
            other_login = await _login_account(other, other_name)
            headers = {"X-CSRF-Token": owner_login["csrfToken"]}
            other_headers = {"X-CSRF-Token": other_login["csrfToken"]}
            course = await owner.post(
                "/api/courses",
                headers=headers,
                json={"name": "课程", "examAt": None, "idempotencyKey": "course"},
            )
            assert course.status_code == 201, course.text
            course_id = course.json()["id"]
            consent = await owner.post(
                "/api/model-consents",
                headers=headers,
                json={
                    "purpose": "material_processing",
                    "courseIds": [course_id],
                    "dataCategories": ["course_text", "source_metadata"],
                    "idempotencyKey": "consent",
                },
            )
            assert consent.status_code == 201, consent.text
            consent_id = consent.json()["id"]
            yield app.state.runtime, owner, other, headers, other_headers, course_id, consent_id
        finally:
            await _delete_test_account(app, owner_name)
            await _delete_test_account(app, other_name)


async def _upload(client, headers, course_id, consent_id, name):
    with pymupdf.open() as pdf:
        pdf.new_page().insert_text((40, 40), f"Readable notes for {name}")
        body = pdf.tobytes()
    response = await client.post(
        f"/api/courses/{course_id}/materials",
        headers=headers,
        data={"idempotencyKey": name, "consentId": consent_id},
        files={"files": (f"{name}.pdf", body, "application/pdf")},
    )
    assert response.status_code == 202, response.text
    (receipt,) = response.json()["jobs"]
    return receipt


def _failure(delay):
    return WorkflowFailed(
        status="failed",
        result=None,
        error=WorkflowError(
            code="MODEL_UNAVAILABLE",
            stage="extract_knowledge",
            message="模型暂不可用。",
            details={"retry_after_seconds": delay},
            retryable=True,
        ),
    )


def test_jobs_polling_listing_account_isolation_and_pending_cancellation(database_url, tmp_path):
    async def exercise():
        async with _setup(database_url, tmp_path) as setup:
            _, owner, other, headers, other_headers, course_id, consent_id = setup
            receipt = await _upload(owner, headers, course_id, consent_id, "first")
            job_path = f"/api/jobs/{receipt['jobId']}"
            pending = await owner.get(job_path)
            assert pending.status_code == 200, pending.text
            assert pending.json()["attempt"] == 1
            assert pending.json()["status"] == "pending"
            assert pending.json()["result"] is pending.json()["error"] is None
            assert pending.headers["Cache-Control"] == "private, no-store"

            assert (await other.get(job_path)).status_code == 404
            assert (await owner.get("/api/jobs/missing")).status_code == 404
            assert (await other.get("/api/jobs")).json() == {"items": [], "total": 0}
            assert (
                await other.post(
                    f"{job_path}/cancel", headers=other_headers, json={"idempotencyKey": "stranger"}
                )
            ).status_code == 404
            assert (
                await owner.post(f"{job_path}/cancel", json={"idempotencyKey": "missing-csrf"})
            ).status_code == 403

            command = {"idempotencyKey": "cancel"}
            cancelled = await owner.post(f"{job_path}/cancel", headers=headers, json=command)
            assert cancelled.status_code == 200, cancelled.text
            assert cancelled.json()["status"] == "cancelled"
            assert cancelled.json()["error"]["code"] == "JOB_CANCELLED"
            assert cancelled.json()["error"]["requestId"] == cancelled.headers["X-Request-Id"]
            assert (tmp_path / f"{receipt['resourceId']}.pdf").is_file()
            assert (
                await owner.post(f"{job_path}/cancel", headers=headers, json=command)
            ).json() == cancelled.json()
            assert (await owner.get(job_path)).json() == cancelled.json()

            second = await _upload(owner, headers, course_id, consent_id, "second")
            listed = await owner.get(
                "/api/jobs",
                params={"limit": 1, "kind": "material_processing", "courseId": course_id},
            )
            assert listed.status_code == 200, listed.text
            assert listed.json()["total"] == 2
            assert [job["jobId"] for job in listed.json()["items"]] == [second["jobId"]]
            filtered = await owner.get("/api/jobs", params={"status": "cancelled"})
            assert filtered.json() == {"items": [cancelled.json()], "total": 1}
            outside_page = await owner.get("/api/jobs", params={"offset": 2})
            assert outside_page.json() == {"items": [], "total": 2}
            different_kind = await owner.get("/api/jobs", params={"kind": "assessment_generation"})
            assert different_kind.json() == {"items": [], "total": 0}

    asyncio.run(exercise())


def test_retry_keeps_attempts_checkpoint_and_provider_deadline(database_url, tmp_path):
    async def exercise():
        async with _setup(database_url, tmp_path) as setup:
            runtime, owner, _, headers, _, course_id, consent_id = setup
            receipt = await _upload(owner, headers, course_id, consent_id, "retry")
            job_id = receipt["jobId"]
            job_path = f"/api/jobs/{job_id}"
            queue = PostgresMaterialJobs(runtime.sessions)
            context = await queue.claim("first-worker")
            assert context is not None and context.job_id == job_id
            checkpoint_key = (job_id, "parse_pages", "test-input-hash")
            async with runtime.sessions.begin() as database:
                database.add(
                    MaterialCheckpointRow(
                        job_id=job_id,
                        stage="parse_pages",
                        input_hash=checkpoint_key[2],
                        generation=context.generation,
                        payload={},
                        completed_at=datetime.now(UTC),
                    )
                )
            await queue.finish_failed(context, _failure(90))
            failed = await owner.get(job_path)
            assert failed.status_code == 200, failed.text
            assert failed.json()["status"] == "failed"
            assert failed.json()["stage"] == "extract_knowledge"
            assert failed.json()["canRetry"] is True
            async with runtime.sessions() as database:
                cooldown = (await database.get(JobRow, job_id)).available_at

            command = {"idempotencyKey": "same-retry"}
            first, replay = await asyncio.gather(
                owner.post(f"{job_path}/retry", headers=headers, json=command),
                owner.post(f"{job_path}/retry", headers=headers, json=command),
            )
            assert first.status_code == replay.status_code == 202, (first.text, replay.text)
            assert first.json() == replay.json() == receipt
            assert await queue.claim("early-worker") is None
            async with runtime.sessions.begin() as database:
                row = await database.get(JobRow, job_id)
                assert row.attempt == 1 and row.available_at == cooldown
                assert await database.get(MaterialCheckpointRow, checkpoint_key) is not None
                # Let the provider cooldown expire without a wall-clock wait in the test.
                row.available_at = datetime.now(UTC)

            resumed = await queue.claim("second-worker")
            assert resumed is not None and resumed.job_id == job_id
            assert resumed.attempt == 2 and resumed.generation == context.generation + 1

            cancelled = await owner.post(
                f"{job_path}/cancel", headers=headers, json={"idempotencyKey": "running-cancel"}
            )
            assert cancelled.status_code == 200, cancelled.text
            assert cancelled.json()["status"] == "running"
            assert cancelled.json()["cancelRequested"] is True
            with pytest.raises(ContractError) as blocked:
                async with runtime.sessions.begin() as database:
                    await queue.lock_publication(database, resumed)
            assert blocked.value.code == "JOB_CANCELLED"
            await queue.finish_failed(resumed, _failure(90))
            terminal = await owner.get(job_path)
            assert terminal.json()["status"] == "cancelled"
            assert terminal.json()["error"]["code"] == "JOB_CANCELLED"
            assert terminal.json()["canRetry"] is False
            rejected = await owner.post(
                f"{job_path}/retry", headers=headers, json={"idempotencyKey": "new-retry"}
            )
            assert rejected.status_code == 409
            assert rejected.json()["error"]["code"] == "INVALID_STATE"

    asyncio.run(exercise())


def test_cancel_waiting_for_publication_preserves_the_published_result(database_url, tmp_path):
    async def exercise():
        async with _setup(database_url, tmp_path) as setup:
            runtime, owner, _, headers, _, course_id, consent_id = setup
            receipt = await _upload(owner, headers, course_id, consent_id, "publish")
            job_path = f"/api/jobs/{receipt['jobId']}"
            queue = PostgresMaterialJobs(runtime.sessions)
            context = await queue.claim("publisher")
            assert context is not None and context.job_id == receipt["jobId"]
            async with runtime.sessions.begin() as database:
                job, material, slot, _ = await queue.lock_publication(database, context)
                cancel_request = asyncio.create_task(
                    owner.post(
                        f"{job_path}/cancel",
                        headers=headers,
                        json={"idempotencyKey": "after-publication"},
                    )
                )
                await asyncio.sleep(0)
                material.status = "ready"
                queue.publish_success(job, slot)

            rejected = await cancel_request
            assert rejected.status_code == 409, rejected.text
            assert rejected.json()["error"]["code"] == "JOB_ALREADY_FINISHED"
            succeeded = await owner.get(job_path)
            assert succeeded.status_code == 200, succeeded.text
            assert succeeded.json()["status"] == "succeeded"
            assert succeeded.json()["result"] == {
                "type": "material",
                "materialId": receipt["resourceId"],
                "unparsedPages": [],
            }

    asyncio.run(exercise())
