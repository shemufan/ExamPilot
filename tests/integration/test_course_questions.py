import asyncio
import json
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from test_assessments import TestEmbedding, _seed_sources
from test_job_lifecycle import _setup
from test_job_lifecycle import database_url as isolated_database_url

from app.application.errors import ContractError
from app.application.schemas.agent import QuestionOutput
from app.application.schemas.internal import ModelResponse, ModelUsage
from app.config import Settings
from app.entrypoints.worker.course_questions import execute_course_question_job
from app.infrastructure.db.models.course_question import CourseQuestionRow
from app.infrastructure.db.models.job import JobRow
from app.infrastructure.db.models.material_result import MaterialChunkRow
from app.infrastructure.db.repositories.course_question_processing import (
    PostgresCourseQuestionProcessing,
)
from app.infrastructure.db.repositories.material_jobs import PostgresMaterialJobs
from app.infrastructure.material_model import MaterialModel

pytestmark = pytest.mark.integration
database_url = isolated_database_url


async def _consent(client, headers, course_id):
    response = await client.post(
        "/api/model-consents",
        headers=headers,
        json={
            "purpose": "course_question",
            "courseIds": [course_id],
            "dataCategories": ["course_text", "source_metadata", "user_question"],
            "idempotencyKey": "question-consent",
        },
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


async def _submit(client, headers, course_id, consent, *, key="ask", question="时间片是什么？"):
    response = await client.post(
        f"/api/courses/{course_id}/questions",
        headers=headers,
        json={"question": question, "consentId": consent, "idempotencyKey": key},
    )
    assert response.status_code == 202, response.text
    return response.json()


class FixtureAnswer:
    def __init__(self, queue, action=None):
        self.queue = queue
        self.action = action
        self.calls = 0

    async def generate_structured(self, ctx, request):
        self.calls += 1
        await self.queue.reserve(ctx, 1)
        if self.action is not None:
            await self.action()
        return ModelResponse(
            model_id="fixture",
            output=QuestionOutput(
                schema_version="1.0",
                answer_parts=[
                    {
                        "type": "general_explanation",
                        "text": "任务按时间片轮流使用处理器。",
                        "source_chunk_ids": [],
                    }
                ],
                limitations=[],
            ),
            usage=ModelUsage(input_tokens=1, output_tokens=1),
            latency_ms=1,
            cost_micros=1,
        )


def test_course_question_http_worker_and_invalidated_sources(database_url, tmp_path):
    async def exercise():
        async with _setup(database_url, tmp_path) as setup:
            runtime, owner, other, headers, other_headers, course_id, material_consent = setup
            course_path = f"/api/courses/{course_id}"
            request_path = f"{course_path}/questions"
            consent = await _consent(owner, headers, course_id)
            other_course = await owner.post(
                "/api/courses",
                headers=headers,
                json={"name": "另一门课", "examAt": None, "idempotencyKey": "other-course"},
            )
            assert other_course.status_code == 201, other_course.text
            _, chunk_ids = await _seed_sources(runtime, course_id)
            await _seed_sources(runtime, other_course.json()["id"])

            payload = {"question": "时间片是什么？", "consentId": consent, "idempotencyKey": "ask"}
            assert (await owner.post(request_path, json=payload)).status_code == 403
            assert (
                await other.post(request_path, headers=other_headers, json=payload)
            ).status_code == 404
            invalid = await owner.post(
                request_path, headers=headers, json=payload | {"question": "  "}
            )
            assert invalid.json()["error"]["code"] == "INVALID_INPUT"
            no_consent = await owner.post(
                request_path, headers=headers, json=payload | {"consentId": material_consent}
            )
            assert no_consent.json()["error"]["code"] == "MODEL_CONSENT_REQUIRED"
            first, second = await asyncio.gather(
                owner.post(request_path, headers=headers, json=payload),
                owner.post(request_path, headers=headers, json=payload),
            )
            assert first.status_code == second.status_code == 202
            assert first.json() == second.json()
            receipt = first.json()
            assert receipt["status"] == "pending"
            assert receipt["resourceId"] is None
            conflict = await owner.post(
                request_path, headers=headers, json=payload | {"question": "另一个问题"}
            )
            assert conflict.status_code == 409
            assert conflict.json()["error"]["code"] == "IDEMPOTENCY_CONFLICT"

            job_id = receipt["jobId"]
            job_path = f"/api/jobs/{job_id}"
            assert (await other.get(job_path)).status_code == 404
            assert (await owner.get(job_path)).json()["stage"] == "load_scope"
            async with runtime.sessions() as database:
                record = await database.get(CourseQuestionRow, job_id)
                result_path = f"/api/course-questions/{record.id}"
            assert (await owner.get(result_path)).status_code == 404

            def model_reply(request):
                sent = json.loads(request.content)
                evidence = json.loads(sent["messages"][-1]["content"])["evidence_chunks"]
                assert {chunk["chunk_id"] for chunk in evidence} == set(chunk_ids)
                assert sent["max_tokens"] == 2048
                return httpx.Response(
                    200,
                    json={
                        "choices": [
                            {
                                "finish_reason": "stop",
                                "message": {
                                    "content": json.dumps(
                                        {
                                            "schema_version": "1.0",
                                            "answer_parts": [
                                                {
                                                    "type": "course_evidence",
                                                    "text": "Evidence number 1.",
                                                    "source_chunk_ids": [chunk_ids[0]],
                                                },
                                                {
                                                    "type": "general_explanation",
                                                    "text": "资源可以按时间轮换分配。",
                                                    "source_chunk_ids": [],
                                                },
                                            ],
                                            "limitations": [],
                                        }
                                    )
                                },
                            }
                        ],
                        "usage": {"prompt_tokens": 20, "completion_tokens": 10},
                    },
                )

            queue = PostgresMaterialJobs(runtime.sessions)
            processing = PostgresCourseQuestionProcessing(queue, TestEmbedding())
            ctx = await queue.claim("question-test")
            assert ctx.job_id == job_id
            assert ctx.budget_micros == 100_000
            settings = Settings(
                app_env="test",
                llm_base_url="https://example.test",
                llm_api_key="fixture",
                llm_model="fixture",
                llm_input_micros_per_million=10,
                llm_output_micros_per_million=10,
            )
            async with httpx.AsyncClient(transport=httpx.MockTransport(model_reply)) as client:
                await execute_course_question_job(
                    queue, ctx, processing, MaterialModel(settings, queue, client)
                )

            job = (await owner.get(job_path)).json()
            assert job["status"] == "succeeded", job
            assert job["result"] == {"type": "course_question", "questionId": job["resourceId"]}
            assert result_path.endswith(job["resourceId"])
            listed = await owner.get(
                "/api/jobs", params={"kind": "course_question", "courseId": course_id}
            )
            assert listed.json() == {"items": [job], "total": 1}
            answer = await owner.get(result_path)
            assert answer.status_code == 200, answer.text
            assert answer.headers["Cache-Control"] == "private, no-store"
            assert (await other.get(result_path)).status_code == 404
            assert answer.json()["answerParts"][1]["sources"] == []
            (source,) = answer.json()["answerParts"][0]["sources"]
            assert source["chunkId"] == chunk_ids[0]
            assert (source["fileName"], source["page"], source["valid"]) == ("fixture.pdf", 1, True)
            material_path = f"/api/materials/{source['materialId']}"
            preview = await owner.get(f"{material_path}/delete-preview")
            deleted = await owner.delete(
                material_path,
                headers=headers
                | {
                    "X-Delete-Token": preview.json()["deleteToken"],
                    "Idempotency-Key": "delete-pdf",
                },
            )
            assert deleted.status_code == 200, deleted.text
            assert (await owner.get(result_path)).json()["answerParts"][0]["sources"] == [
                source | {"valid": False}
            ]
            course_preview = await owner.get(f"{course_path}/delete-preview")
            deleted_course = await owner.delete(
                course_path,
                headers=headers
                | {
                    "X-Delete-Token": course_preview.json()["deleteToken"],
                    "Idempotency-Key": "delete-course",
                },
            )
            assert deleted_course.status_code == 200, deleted_course.text
            assert (await owner.get(job_path)).status_code == 404
            assert (await owner.get(result_path)).status_code == 404

    asyncio.run(exercise())


@pytest.mark.parametrize("change", ["cancel", "revoke", "source"])
def test_course_question_does_not_publish_after_input_changes(database_url, tmp_path, change):
    async def exercise():
        async with _setup(database_url, tmp_path) as setup:
            runtime, owner, _, headers, _, course_id, _ = setup
            consent = await _consent(owner, headers, course_id)
            _, chunk_ids = await _seed_sources(runtime, course_id)
            receipt = await _submit(owner, headers, course_id, consent)
            job_id = receipt["jobId"]
            path = f"/api/jobs/{job_id}"
            expected = {
                "cancel": ("cancelled", "JOB_CANCELLED"),
                "revoke": ("failed", "MODEL_CONSENT_REVOKED"),
                "source": ("failed", "INVALID_SOURCE"),
            }

            async def change_input():
                if change == "cancel":
                    response = await owner.post(
                        f"{path}/cancel", headers=headers, json={"idempotencyKey": "cancel"}
                    )
                    assert response.status_code == 200, response.text
                elif change == "revoke":
                    response = await owner.delete(f"/api/model-consents/{consent}", headers=headers)
                    assert response.status_code == 204, response.text
                else:
                    async with runtime.sessions.begin() as database:
                        chunk = await database.get(MaterialChunkRow, chunk_ids[0])
                        chunk.valid = False

            queue = PostgresMaterialJobs(runtime.sessions)
            ctx = await queue.claim("change-test")
            model = FixtureAnswer(queue, change_input)
            await execute_course_question_job(
                queue, ctx, PostgresCourseQuestionProcessing(queue, TestEmbedding()), model
            )
            job = (await owner.get(path)).json()
            assert (job["status"], job["error"]["code"]) == expected[change], job
            assert job["resourceId"] is None
            assert model.calls == 1
            async with runtime.sessions() as database:
                row = await database.get(CourseQuestionRow, job_id)
                assert row.published_at is None

    asyncio.run(exercise())


def test_irrelevant_material_returns_general_answer_without_citations(database_url, tmp_path):
    class NoMatchAnswer(FixtureAnswer):
        async def generate_structured(self, ctx, request):
            response = await super().generate_structured(ctx, request)
            payload = json.loads(request.messages[-1].content)
            if self.calls == 1:
                assert payload["evidence_chunks"]
                output = QuestionOutput(
                    schema_version="1.0", answer_parts=[], limitations=["讲义未提及。"]
                )
            else:
                assert payload == {"question": "同济大学是什么学校？"}
                output = QuestionOutput(
                    schema_version="1.0",
                    answer_parts=[
                        {
                            "type": "general_explanation",
                            "text": "同济大学位于上海。",
                            "source_chunk_ids": [],
                        }
                    ],
                    limitations=[],
                )
            return response.model_copy(update={"output": output})

    async def exercise():
        async with _setup(database_url, tmp_path) as setup:
            runtime, owner, other, headers, _, course_id, _ = setup
            await _seed_sources(runtime, course_id)
            consent = await _consent(owner, headers, course_id)
            receipt = await _submit(
                owner, headers, course_id, consent, question="同济大学是什么学校？"
            )
            queue = PostgresMaterialJobs(runtime.sessions)
            ctx = await queue.claim("general-answer-test")
            assert ctx.job_id == receipt["jobId"]
            model = NoMatchAnswer(queue)
            await execute_course_question_job(
                queue, ctx, PostgresCourseQuestionProcessing(queue, TestEmbedding()), model
            )
            job = (await owner.get(f"/api/jobs/{ctx.job_id}")).json()
            assert job["status"] == "succeeded" and model.calls == 2
            path = f"/api/course-questions/{job['resourceId']}"
            result = (await owner.get(path)).json()
            assert result["limitations"] == []
            assert result["answerParts"] == [
                {"type": "general_explanation", "text": "同济大学位于上海。", "sources": []}
            ]
            assert (await other.get(path)).status_code == 404
            async with runtime.sessions() as database:
                row = await database.get(JobRow, ctx.job_id)
                assert row.spent_micros == 2

    asyncio.run(exercise())


def test_course_question_retry_preserves_budget_and_enables_general_answer(database_url, tmp_path):
    async def exercise():
        async with _setup(database_url, tmp_path) as setup:
            runtime, owner, _, headers, _, course_id, _ = setup
            consent = await _consent(owner, headers, course_id)
            receipt = await _submit(owner, headers, course_id, consent)
            job_id = receipt["jobId"]
            path = f"/api/jobs/{job_id}"

            async def model_temporarily_unavailable():
                raise ContractError(
                    "MODEL_UNAVAILABLE", "延迟后重试。", True, details={"retry_after_seconds": 45}
                )

            queue = PostgresMaterialJobs(runtime.sessions)
            processing = PostgresCourseQuestionProcessing(queue, TestEmbedding())
            first = await queue.claim("retry-test-1")
            await execute_course_question_job(
                queue, first, processing, FixtureAnswer(queue, model_temporarily_unavailable)
            )
            failed = (await owner.get(path)).json()
            assert failed["status"] == "failed", failed
            assert failed["canRetry"] is True
            retried = await owner.post(
                f"{path}/retry", headers=headers, json={"idempotencyKey": "retry"}
            )
            assert retried.status_code == 202, retried.text
            assert retried.json() == receipt
            assert await queue.claim("too-early") is None
            async with runtime.sessions.begin() as database:
                job_row = await database.get(JobRow, job_id)
                job_row.available_at = datetime.now(UTC) - timedelta(seconds=1)
            again = await queue.claim("retry-test-2")
            assert (again.attempt, again.spent_micros) == (2, 1)
            await execute_course_question_job(queue, again, processing, FixtureAnswer(queue))
            finished = (await owner.get(path)).json()
            assert finished["status"] == "succeeded", finished
            result = (await owner.get(f"/api/course-questions/{finished['resourceId']}")).json()
            assert result["answerParts"] == [
                {
                    "type": "general_explanation",
                    "text": "任务按时间片轮流使用处理器。",
                    "sources": [],
                }
            ]

    asyncio.run(exercise())
