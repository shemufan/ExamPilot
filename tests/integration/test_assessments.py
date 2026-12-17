import asyncio
import json
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from test_job_lifecycle import _setup
from test_job_lifecycle import database_url as isolated_database_url

from app.application.schemas.agent import AssessmentOutput
from app.application.schemas.internal import ModelResponse, ModelUsage
from app.entrypoints.worker.assessments import execute_assessment_job
from app.infrastructure.db.models.course import CourseRow
from app.infrastructure.db.models.material import MaterialRow
from app.infrastructure.db.models.material_result import (
    KnowledgePointRow,
    KnowledgeSourceRow,
    MaterialChunkRow,
)
from app.infrastructure.db.repositories.assessment_processing import (
    PostgresAssessmentProcessing,
)
from app.infrastructure.db.repositories.material_jobs import PostgresMaterialJobs

pytestmark = pytest.mark.integration
database_url = isolated_database_url


class TestEmbedding:
    __test__ = False

    @staticmethod
    def query_vector(_query):
        return [1.0] + [0.0] * 383

    @staticmethod
    def token_count(_text):
        return 10


class FixtureModel:
    def __init__(self, jobs):
        self.jobs = jobs
        self.batch_sizes = []

    async def generate_structured(self, ctx, request):
        await self.jobs.reserve(ctx, 1)
        batch = json.loads(request.messages[-1].content)
        self.batch_sizes.append(batch["question_count"])
        sources = {
            p["knowledge_point_id"]: p["source_chunk_ids"][0] for p in batch["knowledge_points"]
        }
        questions = []
        for allocation in batch["question_allocations"]:
            point_id = allocation["knowledge_point_id"]
            for _ in range(allocation["count"]):
                number = len(questions) + 1
                questions.append(
                    {
                        "local_key": f"q_{number}",
                        "knowledge_point_id": point_id,
                        "stem": f"Batch {len(self.batch_sizes)} question {number}?",
                        "options": [{"option_id": x, "text": f"Option {x}"} for x in "ABCD"],
                        "correct_option_id": "B",
                        "explanation": "Fixture explanation.",
                        "source_chunk_ids": [sources[point_id]],
                    }
                )
        return ModelResponse(
            model_id="fixture",
            output=AssessmentOutput(schema_version="1.0", questions=questions),
            usage=ModelUsage(input_tokens=10, output_tokens=10),
            latency_ms=1,
            cost_micros=1,
        )


async def _seed_sources(runtime, course_id):
    material_id = str(uuid4())
    point_ids = [str(uuid4()), str(uuid4())]
    chunk_ids = [str(uuid4()), str(uuid4())]
    async with runtime.sessions.begin() as database:
        course = await database.get(CourseRow, course_id)
        database.add(
            MaterialRow(
                id=material_id,
                user_id=course.user_id,
                course_id=course_id,
                file_name="fixture.pdf",
                sha256=bytes(32),
                size_bytes=100,
                page_count=2,
                status="ready",
                revision=1,
                unparsed_pages=[],
                created_at=datetime.now(UTC),
            )
        )
        await database.flush()
        for index, (point_id, chunk_id) in enumerate(zip(point_ids, chunk_ids, strict=True), 1):
            database.add(
                MaterialChunkRow(
                    id=chunk_id,
                    material_id=material_id,
                    page=index,
                    ordinal=1,
                    text=f"Evidence number {index}.",
                    embedding=TestEmbedding.query_vector(""),
                    valid=True,
                )
            )
            database.add(
                KnowledgePointRow(
                    id=point_id,
                    course_id=course_id,
                    normalized_key=f"fixture{index}",
                    title=f"Point {index}",
                    chapter="Unit",
                    description="An exam point.",
                    revision=1,
                    included=True,
                    origin="generated",
                )
            )
            await database.flush()
            database.add(
                KnowledgeSourceRow(knowledge_point_id=point_id, chunk_id=chunk_id, current=True)
            )
    return point_ids, chunk_ids


async def _consent(client, headers, course_id):
    response = await client.post(
        "/api/model-consents",
        headers=headers,
        json={
            "purpose": "assessment_generation",
            "courseIds": [course_id],
            "dataCategories": ["course_text", "source_metadata", "knowledge_summary"],
            "idempotencyKey": "consent_assessment",
        },
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


async def _paper(runtime, client, headers, course_id, payload):
    receipt = await client.post(
        f"/api/courses/{course_id}/assessments", headers=headers, json=payload
    )
    assert receipt.status_code == 202, receipt.text
    job_id = receipt.json()["jobId"]
    replay = await client.post(
        f"/api/courses/{course_id}/assessments", headers=headers, json=payload
    )
    assert receipt.json() == replay.json()
    assert (await client.get(f"/api/jobs/{job_id}")).json()["status"] == "pending"
    jobs = PostgresMaterialJobs(runtime.sessions)
    ctx = await jobs.claim("assessment_test")
    assert ctx.job_id == job_id
    model = FixtureModel(jobs)
    await execute_assessment_job(
        jobs, ctx, PostgresAssessmentProcessing(jobs, TestEmbedding()), model
    )
    job = await client.get(f"/api/jobs/{job_id}")
    assert job.status_code == 200, job.text
    assert job.json()["status"] == "succeeded", job.text
    assessment_id = job.json()["result"]["assessmentId"]
    assert job.json()["result"] == {"type": "assessment", "assessmentId": assessment_id}
    paper = await client.get(f"/api/assessments/{assessment_id}")
    assert paper.status_code == 200, paper.text
    assert "correctOptionId" not in paper.text
    assert "explanation" not in paper.text
    return (
        f"/api/assessments/{assessment_id}",
        paper.json()["questions"],
        model.batch_sizes,
    )


def test_assessment_worker_submission_feedback_and_retake(database_url, tmp_path):
    async def exercise():
        async with _setup(database_url, tmp_path) as setup:
            runtime, owner, other, headers, other_headers, course_id, _ = setup
            point_ids, chunk_ids = await _seed_sources(runtime, course_id)
            course_path = f"/api/courses/{course_id}"
            decision = await owner.put(
                f"{course_path}/diagnostic-decision",
                headers=headers,
                json={
                    "revision": 1,
                    "decision": "deferred",
                },
            )
            assert decision.json()["diagnosticDecision"] == "deferred"
            stale = await owner.put(
                f"{course_path}/diagnostic-decision",
                headers=headers,
                json={
                    "revision": 1,
                    "decision": "skipped",
                },
            )
            assert stale.status_code == 409
            virgin = (await owner.get(f"{course_path}/mastery")).json()["items"]
            assert [item["planningBasis"] for item in virgin] == ["unknown", "unknown"]

            consent_id = await _consent(owner, headers, course_id)
            payload = {
                "kind": "diagnostic",
                "questionCount": 11,
                "consentId": consent_id,
                "idempotencyKey": "diagnostic",
            }
            insufficient = await owner.post(
                f"{course_path}/assessments",
                headers=headers,
                json={
                    **payload,
                    "knowledgePointIds": [str(uuid4())],
                },
            )
            assert insufficient.status_code == 422
            assert insufficient.json()["error"]["code"] == "INSUFFICIENT_EVIDENCE"
            path, questions, batch_sizes = await _paper(runtime, owner, headers, course_id, payload)
            assert batch_sizes == [10, 1]
            assert len(questions) == 11
            assert (await owner.get(f"{course_path}/assessments")).json()["total"] == 1
            assert (await owner.get(f"{course_path}/assessments?status=submitted")).json()[
                "total"
            ] == 0
            assert (await owner.get(f"{path}/results")).status_code == 409
            assert (await other.get(path)).status_code == 404
            assert (await other.get(f"{path}/results")).status_code == 404

            body = {
                "answers": [{"questionId": q["id"], "optionId": "B"} for q in questions],
                "idempotencyKey": "submit",
            }
            incomplete = await owner.post(
                f"{path}/submissions",
                headers=headers,
                json={
                    **body,
                    "answers": body["answers"][:1],
                },
            )
            assert incomplete.status_code == 422
            assert incomplete.json()["error"]["code"] == "INVALID_ANSWERS"
            first, second = await asyncio.gather(
                owner.post(f"{path}/submissions", headers=headers, json=body),
                owner.post(f"{path}/submissions", headers=headers, json=body),
            )
            assert first.status_code == second.status_code == 200, first.text
            assert first.json() == second.json()
            assert first.json()["score"] == 100
            assert (await owner.get(course_path)).json()["diagnosticDecision"] == "completed"

            retest, questions2, _ = await _paper(
                runtime,
                owner,
                headers,
                course_id,
                {
                    **payload,
                    "kind": "retest",
                    "knowledgePointIds": [point_ids[0]],
                    "questionCount": 1,
                    "idempotencyKey": "retest",
                },
            )
            body2 = {
                "answers": [{"questionId": questions2[0]["id"], "optionId": "A"}],
                "idempotencyKey": "submit_again",
            }
            second_result = await owner.post(f"{retest}/submissions", headers=headers, json=body2)
            assert second_result.status_code == 200, second_result.text
            assert second_result.json()["score"] == 0
            measured = second_result.json()["masteryUpdates"][0]
            assert measured["measuredScore"] == 0
            self_url = f"/api/knowledge-points/{point_ids[0]}/self-assessment"
            self_rating = await owner.put(
                self_url,
                headers=headers,
                json={"revision": measured["revision"], "score": 40},
            )
            assert self_rating.status_code == 200, self_rating.text
            assert self_rating.json()["mastery"]["planningScore"] == 40

            question_id = questions2[0]["id"]
            submission_url = f"{retest}/submissions/{second_result.json()['submissionId']}"
            original_preview = (await owner.get(f"{submission_url}/delete-preview")).json()
            feedback = await owner.post(
                f"{retest}/questions/{question_id}/feedback",
                headers=headers,
                json={
                    "reason": "Ambiguous option",
                    "idempotencyKey": "feedback",
                },
            )
            assert feedback.status_code == 200, feedback.text
            updated = feedback.json()["result"]
            assert updated["score"] is None
            assert updated["masteryUpdates"][0]["measuredScore"] == 100
            assert updated["masteryUpdates"][0]["planningScore"] == 40
            replay = await owner.post(f"{retest}/submissions", headers=headers, json=body2)
            assert replay.json() == second_result.json()
            same_answers = await owner.post(
                f"{retest}/submissions",
                headers=headers,
                json={**body2, "idempotencyKey": "fresh"},
            )
            assert same_answers.json()["score"] is None

            # The only question in this paper was flagged and must not be reissued.
            retry_body = {"idempotencyKey": "attempt1"}
            blocked = await owner.post(f"{retest}/retakes", headers=headers, json=retry_body)
            assert blocked.status_code == 409
            assert (await owner.get(retest)).status_code == 200

            current = (await owner.get(f"{course_path}/mastery")).json()["items"][0]
            cleared = await owner.put(
                self_url,
                headers=headers,
                json={"revision": current["revision"], "score": None},
            )
            assert cleared.json()["mastery"]["planningBasis"] == "measurement"
            assert cleared.json()["mastery"]["planningScore"] == 100

            again = f"{path}/retakes"
            assert (
                await other.post(again, headers=other_headers, json=retry_body)
            ).status_code == 404
            assert (await owner.post(again, json=retry_body)).status_code == 403
            created, duplicate = await asyncio.gather(
                owner.post(again, headers=headers, json=retry_body),
                owner.post(again, headers=headers, json={"idempotencyKey": "attempt2"}),
            )
            assert created.status_code == 200, created.text
            assert created.json() == duplicate.json()
            assert created.json()["submissionId"] is None
            retry_path = f"/api/assessments/{created.json()['id']}"
            assert retry_path != path
            paper = (await owner.get(retry_path)).json()
            assert paper["status"] == "ready"
            assert [q["stem"] for q in paper["questions"]] == [q["stem"] for q in questions]
            assert all("correctOptionId" not in q for q in paper["questions"])
            assert (
                await owner.post(f"{retry_path}/retakes", headers=headers, json=retry_body)
            ).status_code == 409
            answer = {
                "answers": [{"questionId": q["id"], "optionId": "A"} for q in paper["questions"]],
                "idempotencyKey": "new_submission",
            }
            retry_result = await owner.post(
                f"{retry_path}/submissions", headers=headers, json=answer
            )
            assert retry_result.status_code == 200, retry_result.text
            assert retry_result.json()["submissionId"] != first.json()["submissionId"]
            assert (await owner.get(f"{path}/results")).json()["submissionId"] == first.json()[
                "submissionId"
            ]
            assert (
                await owner.post(again, headers=headers, json=retry_body)
            ).json() == created.json()

            rejected = await owner.delete(
                submission_url,
                headers={
                    **headers,
                    "X-Delete-Token": original_preview["deleteToken"],
                    "Idempotency-Key": "remove",
                },
            )
            assert rejected.status_code == 409
            preview = (await owner.get(f"{submission_url}/delete-preview")).json()
            assert preview["counts"]["submissions"] == 1
            delete_headers = {
                **headers,
                "X-Delete-Token": preview["deleteToken"],
                "Idempotency-Key": "remove",
            }
            private = await other.delete(
                submission_url, headers={**delete_headers, **other_headers}
            )
            assert private.status_code == 404
            removed = await owner.delete(submission_url, headers=delete_headers)
            assert removed.status_code == 200, removed.text
            assert (
                await owner.delete(submission_url, headers=delete_headers)
            ).json() == removed.json()
            assert (await owner.get(retest)).status_code == 404
            assert (
                await owner.post(f"{retest}/submissions", headers=headers, json=body2)
            ).status_code == 409

            affected, affected_questions, _ = await _paper(
                runtime,
                owner,
                headers,
                course_id,
                {
                    **payload,
                    "kind": "retest",
                    "knowledgePointIds": [point_ids[0]],
                    "questionCount": 1,
                    "idempotencyKey": "invalidated_source",
                },
            )
            async with runtime.sessions.begin() as database:
                chunk = await database.get(MaterialChunkRow, chunk_ids[0])
                chunk.valid = False
            result = await owner.post(
                f"{affected}/submissions",
                headers=headers,
                json={
                    "answers": [{"questionId": affected_questions[0]["id"], "optionId": "B"}],
                    "idempotencyKey": "invalid_source_answer",
                },
            )
            assert result.status_code == 200, result.text
            assert result.json()["score"] is None
            assert result.json()["questionResults"][0]["validity"] == "invalid"
            assert result.json()["questionResults"][0]["sources"][0]["valid"] is False

            invalid_retry = await owner.post(
                f"{affected}/retakes", headers=headers, json=retry_body
            )
            assert invalid_retry.status_code == 409

            course_preview = (await owner.get(f"{course_path}/delete-preview")).json()
            assert course_preview["counts"]["assessments"] == 4
            assert course_preview["counts"]["submissions"] == 3
            deleted_course = await owner.delete(
                course_path,
                headers={
                    **headers,
                    "X-Delete-Token": course_preview["deleteToken"],
                    "Idempotency-Key": "delete_course",
                },
            )
            assert deleted_course.status_code == 200, deleted_course.text
            assert (await owner.get(path)).status_code == 404

    asyncio.run(exercise())


@pytest.mark.parametrize("change", ["source", "consent", "cancel"])
def test_assessment_job_checks_changes_before_model_call(database_url, tmp_path, change):
    async def exercise():
        async with _setup(database_url, tmp_path) as setup:
            runtime, owner, other, headers, _, course_id, _ = setup
            point_ids, chunk_ids = await _seed_sources(runtime, course_id)
            consent_id = await _consent(owner, headers, course_id)
            new_job = await owner.post(
                f"/api/courses/{course_id}/assessments",
                headers=headers,
                json={
                    "kind": "retest",
                    "questionCount": 1,
                    "knowledgePointIds": point_ids[:1],
                    "consentId": consent_id,
                    "idempotencyKey": "pending",
                },
            )
            assert new_job.status_code == 202, new_job.text
            job_id = new_job.json()["jobId"]
            job_path = f"/api/jobs/{job_id}"
            assert (await other.get(job_path)).status_code == 404
            jobs = PostgresMaterialJobs(runtime.sessions)
            ctx = await jobs.claim("assessment_test")
            assert ctx.job_id == job_id
            if change == "source":
                async with runtime.sessions.begin() as database:
                    # Only supplemental evidence changed. The selected point retains its source.
                    supplemental = await database.get(MaterialChunkRow, chunk_ids[1])
                    supplemental.valid = False
                expected = ("failed", "INPUT_CHANGED")
            elif change == "consent":
                revoke = await owner.delete(f"/api/model-consents/{consent_id}", headers=headers)
                assert revoke.status_code == 204, revoke.text
                expected = ("failed", "MODEL_CONSENT_REVOKED")
            else:
                cancel = await owner.post(
                    f"{job_path}/cancel", headers=headers, json={"idempotencyKey": "cancel"}
                )
                assert cancel.status_code == 200, cancel.text
                assert cancel.json()["cancelRequested"] is True
                expected = ("cancelled", "JOB_CANCELLED")
            model = FixtureModel(jobs)
            await execute_assessment_job(
                jobs, ctx, PostgresAssessmentProcessing(jobs, TestEmbedding()), model
            )
            job = await owner.get(job_path)
            assert job.status_code == 200, job.text
            assert (job.json()["status"], job.json()["error"]["code"]) == expected
            assert job.json()["result"] is None
            assert model.batch_sizes == []
            assert (await owner.get(f"/api/courses/{course_id}/assessments")).json()["total"] == 0

    asyncio.run(exercise())
