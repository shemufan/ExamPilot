import asyncio
from datetime import UTC, datetime, timedelta
from json import loads
from uuid import uuid4

import pytest
from sqlalchemy import select
from test_assessments import TestEmbedding, _seed_sources
from test_job_lifecycle import _setup
from test_job_lifecycle import database_url as isolated_database_url

from app.application.errors import ContractError
from app.application.schemas.agent import PlanningOutput
from app.application.schemas.internal import (
    ModelResponse,
    ModelUsage,
    WorkflowError,
    WorkflowFailed,
)
from app.entrypoints.worker.plans import execute_plan_job
from app.infrastructure.db.models.job import JobRow
from app.infrastructure.db.models.material_result import (
    AiSlotRow,
    KnowledgePointRow,
    MaterialChunkRow,
)
from app.infrastructure.db.repositories.material_jobs import PostgresMaterialJobs
from app.infrastructure.db.repositories.plan_processing import PostgresPlanProcessing

pytestmark = pytest.mark.integration
database_url = isolated_database_url


class FixturePlanner:
    def __init__(self, jobs):
        self.jobs = jobs

    async def generate_structured(self, ctx, request):
        await self.jobs.reserve(ctx, 1)
        data = loads(request.messages[-1].content)
        existing = {item["task_key"]: item for item in data["remaining_tasks"]}
        local_keys = {key: f"item_{index}" for index, key in enumerate(existing)}
        tasks = [
            {
                "local_key": local_keys[key],
                "existing_task_key": key,
                "course_id": task["course_id"],
                "knowledge_point_ids": task["knowledge_point_ids"],
                "title": task["title"],
                "kind": task["kind"],
                "required": task["required"],
                "estimated_minutes": task["remaining_minutes"],
                "priority": task["priority"],
                "reason": "继续未完成的复习。",
                "dependency_keys": [
                    local_keys.get(dep, dep) for dep in task["dependency_task_keys"]
                ],
            }
            for key, task in existing.items()
        ]
        eligible = set(data["required_knowledge_point_ids"])
        if data["mode"] == "replan":
            eligible &= set(data["allowed_new_knowledge_point_ids"])
        for course in data["courses"]:
            for point in course["knowledge_points"]:
                point_id = point["knowledge_point_id"]
                if point_id in eligible:
                    tasks.append(
                        {
                            "local_key": f"item_{len(tasks)}",
                            "existing_task_key": None,
                            "course_id": course["course_id"],
                            "knowledge_point_ids": [point_id],
                            "title": point["title"],
                            "kind": "review",
                            "required": True,
                            "estimated_minutes": 30,
                            "priority": 3,
                            "reason": "复习考试范围。",
                            "dependency_keys": [],
                        }
                    )
        return ModelResponse(
            model_id="fixture",
            output=PlanningOutput(
                schema_version="1.0",
                tasks=tasks,
                adjustment_reason="根据剩余时长调整。" if data["mode"] == "replan" else None,
            ),
            usage=ModelUsage(input_tokens=10, output_tokens=10),
            latency_ms=1,
            cost_micros=1,
        )


def _assert_status(result, code):
    assert result.status_code == code, result.text
    return result.json()


async def _world(runtime, client, headers, first_course):
    start = (datetime.now(UTC) + timedelta(days=1)).replace(
        hour=9, minute=0, second=0, microsecond=0
    )
    first_exam = (start + timedelta(days=5)).isoformat()
    _assert_status(
        await client.patch(
            f"/api/courses/{first_course}",
            headers=headers,
            json={
                "revision": 1,
                "examAt": first_exam,
            },
        ),
        200,
    )
    second = _assert_status(
        await client.post(
            "/api/courses",
            headers=headers,
            json={
                "name": "第二门课",
                "examAt": (start + timedelta(days=7)).isoformat(),
                "idempotencyKey": "second_course",
            },
        ),
        201,
    )["id"]
    courses = [first_course, second]
    for course in courses:
        await _seed_sources(runtime, course)
    availability = {
        "timezone": "UTC",
        "planningStartAt": start.isoformat(),
        "dailyLimitMinutes": 180,
        "weeklySlots": [{"weekday": day, "start": "09:00", "end": "12:00"} for day in range(1, 8)],
        "dateOverrides": [],
        "revision": 0,
    }
    _assert_status(await client.put("/api/availability", headers=headers, json=availability), 200)
    consent = _assert_status(
        await client.post(
            "/api/model-consents",
            headers=headers,
            json={
                "purpose": "plan_generation",
                "courseIds": courses,
                "dataCategories": [
                    "knowledge_summary",
                    "mastery_summary",
                    "exam_schedule",
                    "availability",
                    "task_progress",
                ],
                "idempotencyKey": "consent_plan",
            },
        ),
        201,
    )["id"]
    return courses, availability, consent


async def _run_plan(runtime, client, other, headers, payload):
    receipt = _assert_status(
        await client.post("/api/plan-drafts", headers=headers, json=payload), 202
    )
    same = _assert_status(await client.post("/api/plan-drafts", headers=headers, json=payload), 202)
    assert same == receipt
    path = f"/api/jobs/{receipt['jobId']}"
    assert (await other.get(path)).status_code == 404
    assert _assert_status(await client.get(path), 200)["stage"] == "load_snapshot"
    queue = PostgresMaterialJobs(runtime.sessions)
    ctx = await queue.claim("planning-worker")
    assert ctx.job_id == receipt["jobId"]
    await execute_plan_job(
        queue, ctx, PostgresPlanProcessing(queue), FixturePlanner(queue), TestEmbedding()
    )
    job = _assert_status(await client.get(path), 200)
    assert job["status"] == "succeeded", job
    assert job["stage"] == "save_draft"
    return f"/api/plan-drafts/{job['result']['draftId']}"


def test_large_plan_invalid_references_still_produce_a_complete_draft(database_url, tmp_path):
    class OutOfScopePlanner:
        async def generate_structured(self, ctx, request):
            data = loads(request.messages[1].content)
            return ModelResponse(
                model_id="fixture",
                output=PlanningOutput.model_validate(
                    {
                        "schema_version": "1.0",
                        "tasks": [
                            {
                                "local_key": "bad",
                                "existing_task_key": None,
                                "course_id": data["courses"][0]["course_id"],
                                "knowledge_point_ids": ["p41"],
                                "title": "Rejected",
                                "kind": "practice",
                                "required": True,
                                "estimated_minutes": 30,
                                "priority": 3,
                                "reason": "Invalid reference.",
                                "dependency_keys": [],
                            }
                        ],
                        "adjustment_reason": None,
                    }
                ),
                usage=ModelUsage(input_tokens=10, output_tokens=10),
                latency_ms=1,
                cost_micros=0,
            )

    async def exercise():
        async with _setup(database_url, tmp_path) as (runtime, owner, other, headers, _, first, _):
            courses, _, consent = await _world(runtime, owner, headers, first)
            async with runtime.sessions.begin() as database:
                database.add_all(
                    [
                        KnowledgePointRow(
                            id=str(uuid4()),
                            course_id=first,
                            normalized_key=f"manual{i}",
                            title=f"Manual {i}",
                            chapter=f"Unit {i // 6}",
                            description="",
                            revision=1,
                            included=True,
                            origin="manual",
                        )
                        for i in range(273)
                    ]
                )
            payload = {
                "mode": "initial",
                "courseIds": courses,
                "basePlanVersionId": None,
                "consentId": consent,
                "idempotencyKey": "large_plan",
            }
            receipt = _assert_status(
                await owner.post("/api/plan-drafts", headers=headers, json=payload), 202
            )
            queue = PostgresMaterialJobs(runtime.sessions)
            ctx = await queue.claim("planning-worker")
            assert ctx.job_id == receipt["jobId"]
            await execute_plan_job(
                queue, ctx, PostgresPlanProcessing(queue), OutOfScopePlanner(), TestEmbedding()
            )
            job = _assert_status(await owner.get(f"/api/jobs/{ctx.job_id}"), 200)
            assert job["status"] == "succeeded", job
            path = f"/api/plan-drafts/{job['result']['draftId']}"
            draft = _assert_status(await owner.get(path), 200)
            assert not draft["canConfirm"] and draft["unscheduledTasks"]
            tasks = draft["tasks"] + draft["unscheduledTasks"]
            ids = [key for task in tasks for key in task["knowledgePointIds"]]
            assert len(ids) == len(set(ids)) == 277 and "p41" not in ids
            assert {task["courseId"] for task in tasks} == set(courses)
            assert (await other.get(path)).status_code == 404
            assert _assert_status(await owner.get("/api/plans/current"), 200) == {"plan": None}

    asyncio.run(exercise())


def test_two_course_plan_drafts_replan_and_progress(database_url, tmp_path):
    async def exercise():
        async with _setup(database_url, tmp_path) as (
            runtime,
            owner,
            other,
            headers,
            other_headers,
            first_course,
            _,
        ):
            courses, availability, consent = await _world(runtime, owner, headers, first_course)
            assert _assert_status(await owner.get("/api/plans/current"), 200) == {"plan": None}
            initial = {
                "mode": "initial",
                "courseIds": courses,
                "basePlanVersionId": None,
                "consentId": consent,
                "idempotencyKey": "initial",
            }
            assert (await owner.post("/api/plan-drafts", json=initial)).status_code == 403
            assert (
                _assert_status(
                    await owner.post(
                        "/api/plan-drafts",
                        headers=headers,
                        json={**initial, "consentId": "invalid"},
                    ),
                    403,
                )["error"]["code"]
                == "MODEL_CONSENT_REQUIRED"
            )
            draft_path = await _run_plan(runtime, owner, other, headers, initial)
            draft = _assert_status(await owner.get(draft_path), 200)
            assert draft["canConfirm"]
            required = [task for task in draft["tasks"] if task["required"]]
            recalls = [task for task in draft["tasks"] if not task["required"]]
            assert len(required) == 4
            assert len(recalls) == 2
            assert all(t["estimatedMinutes"] == 10 and t["dependencyTaskKeys"] for t in recalls)
            assert len({entry["courseId"] for entry in draft["tasks"]}) == 2
            assert all(task["sourceRefs"] for task in draft["tasks"])
            assert (await other.get(draft_path)).status_code == 404
            assert (
                _assert_status(await owner.get("/api/plan-drafts?status=draft"), 200)["total"] == 1
            )
            task_key = draft["tasks"][0]["taskKey"]
            edited = _assert_status(
                await owner.patch(
                    draft_path,
                    headers=headers,
                    json={
                        "revision": draft["revision"],
                        "idempotencyKey": "impossible",
                        "taskEdits": [
                            {
                                "taskKey": task_key,
                                "fixedStartAt": availability["planningStartAt"].replace(
                                    "09:00:00", "07:00:00"
                                ),
                            }
                        ],
                    },
                ),
                200,
            )
            assert not edited["canConfirm"]
            assert edited["unscheduledTasks"][0]["reasonCode"] == "FIXED_SLOT_CONFLICT"
            denied = await owner.post(
                f"{draft_path}/confirm",
                headers=headers,
                json={
                    "revision": edited["revision"],
                    "idempotencyKey": "impossible_confirm",
                },
            )
            assert _assert_status(denied, 409)["error"]["code"] == "SCHEDULE_CONFLICT"
            recovered = _assert_status(
                await owner.patch(
                    draft_path,
                    headers=headers,
                    json={
                        "revision": edited["revision"],
                        "idempotencyKey": "clear",
                        "taskEdits": [
                            {"taskKey": task_key, "fixedStartAt": None, "estimatedMinutes": 35}
                        ],
                    },
                ),
                200,
            )
            assert recovered["canConfirm"]
            decisions = await asyncio.gather(
                *(
                    owner.post(
                        f"{draft_path}/confirm",
                        headers=headers,
                        json={
                            "revision": recovered["revision"],
                            "idempotencyKey": key,
                        },
                    )
                    for key in ("confirm_first", "competing_confirm")
                )
            )
            assert sorted(response.status_code for response in decisions) == [200, 409]
            winning_index = next(
                index for index, response in enumerate(decisions) if response.status_code == 200
            )
            winning_key = ("confirm_first", "competing_confirm")[winning_index]
            published = decisions[winning_index].json()
            replay = _assert_status(
                await owner.post(
                    f"{draft_path}/confirm",
                    headers=headers,
                    json={
                        "revision": recovered["revision"],
                        "idempotencyKey": winning_key,
                    },
                ),
                200,
            )
            assert replay == published
            first = published["plan"]
            assert first["versionNumber"] == 1
            assert (
                _assert_status(await owner.get("/api/plans/current"), 200)["plan"]["id"]
                == first["id"]
            )
            assert (await other.get(f"/api/plans/versions/{first['id']}")).status_code == 404
            assert (
                await other.post(
                    f"{draft_path}/reject",
                    headers=other_headers,
                    json={
                        "revision": 1,
                        "idempotencyKey": "stranger",
                    },
                )
            ).status_code == 404

            done, active = [task for task in first["tasks"] if task["required"]][:2]
            for task, state, remaining in ((done, "completed", 0), (active, "in_progress", 20)):
                updated = _assert_status(
                    await owner.patch(
                        f"/api/plans/current/tasks/{task['taskKey']}/progress",
                        headers=headers,
                        json={
                            "planVersionId": first["id"],
                            "progressRevision": task["progressRevision"],
                            "status": state,
                            "remainingMinutes": remaining,
                            "idempotencyKey": f"progress_{state}",
                        },
                    ),
                    200,
                )
                assert updated["task"]["status"] == state
                assert updated["planImpact"]["reviewSuggested"]
            progress = _assert_status(
                await owner.get("/api/progress", params={"courseId": done["courseId"]}), 200
            )
            assert progress["items"][0]["completionPercent"] == 50
            assert progress["items"][0]["meanMeasuredScore"] is None

            manual_payload = {
                "mode": "manual_adjustment",
                "courseIds": courses,
                "basePlanVersionId": first["id"],
                "consentId": None,
                "idempotencyKey": "manual",
            }
            manual = _assert_status(
                await owner.post("/api/plan-drafts", headers=headers, json=manual_payload), 201
            )
            assert len(manual["tasks"]) == len(first["tasks"]) - 1
            _assert_status(
                await owner.put(
                    "/api/availability",
                    headers=headers,
                    json={
                        **availability,
                        "revision": 1,
                        "dailyLimitMinutes": 170,
                    },
                ),
                200,
            )
            manual_path = f"/api/plan-drafts/{manual['draftId']}"
            assert _assert_status(await owner.get(manual_path), 200)["stale"]
            assert (
                _assert_status(
                    await owner.post(
                        f"{manual_path}/confirm",
                        headers=headers,
                        json={
                            "revision": 1,
                            "idempotencyKey": "confirm_stale",
                        },
                    ),
                    409,
                )["error"]["code"]
                == "STALE_DRAFT"
            )
            rejected = _assert_status(
                await owner.post(
                    f"{manual_path}/reject",
                    headers=headers,
                    json={
                        "revision": 1,
                        "idempotencyKey": "reject_stale",
                    },
                ),
                200,
            )
            assert rejected["currentPlanVersionId"] == first["id"]

            replan_path = await _run_plan(
                runtime,
                owner,
                other,
                headers,
                {
                    **initial,
                    "mode": "replan",
                    "basePlanVersionId": first["id"],
                    "idempotencyKey": "replan",
                },
            )
            replan = _assert_status(await owner.get(replan_path), 200)
            assert replan["canConfirm"]
            assert {t["taskKey"] for t in replan["tasks"]} == {
                t["taskKey"] for t in first["tasks"] if t["taskKey"] != done["taskKey"]
            }
            assert done["taskKey"] not in {task["taskKey"] for task in replan["tasks"]}
            assert (
                next(task for task in replan["tasks"] if task["taskKey"] == active["taskKey"])[
                    "estimatedMinutes"
                ]
                == 20
            )
            second = _assert_status(
                await owner.post(
                    f"{replan_path}/confirm",
                    headers=headers,
                    json={
                        "revision": replan["revision"],
                        "idempotencyKey": "confirm_replan",
                    },
                ),
                200,
            )["plan"]
            assert second["versionNumber"] == 2
            assert (
                next(task for task in second["tasks"] if task["taskKey"] == done["taskKey"])[
                    "status"
                ]
                == "completed"
            )
            carried = next(t for t in second["tasks"] if t["taskKey"] == done["taskKey"])
            assert "undoCompletion" not in carried
            denied = await owner.patch(
                f"/api/plans/current/tasks/{done['taskKey']}/progress",
                headers=headers,
                json={
                    "planVersionId": second["id"],
                    "progressRevision": carried["progressRevision"],
                    "status": "not_started",
                    "remainingMinutes": carried["estimatedMinutes"],
                    "idempotencyKey": "undo_prior_version",
                },
            )
            assert _assert_status(denied, 409)["error"]["code"] == "INVALID_STATE"
            versions = _assert_status(await owner.get("/api/plans/versions?limit=2"), 200)
            assert [item["status"] for item in versions["items"]] == ["active", "superseded"]
            historical = _assert_status(await owner.get(f"/api/plans/versions/{first['id']}"), 200)
            assert historical["tasks"] == first["tasks"]
            jobs = _assert_status(
                await owner.get("/api/jobs", params={"courseId": courses[1]}), 200
            )
            assert {job["kind"] for job in jobs["items"]} == {"plan_generation", "replan"}
            assert _assert_status(await other.get("/api/progress"), 200) == {
                "items": [],
                "total": 0,
            }

    asyncio.run(exercise())


def test_plan_jobs_recheck_leases_consent_and_sources(database_url, tmp_path):
    async def exercise():
        async with _setup(database_url, tmp_path) as (
            runtime,
            owner,
            other,
            headers,
            _other_headers,
            first_course,
            _,
        ):
            courses, _, consent = await _world(runtime, owner, headers, first_course)
            payload = {
                "mode": "initial",
                "courseIds": courses,
                "basePlanVersionId": None,
                "consentId": consent,
            }

            async def enqueue(key):
                receipt = _assert_status(
                    await owner.post(
                        "/api/plan-drafts",
                        headers=headers,
                        json={**payload, "idempotencyKey": key},
                    ),
                    202,
                )
                return receipt["jobId"]

            cancelled = await enqueue("cancelled")
            cancelled_job = _assert_status(
                await owner.post(
                    f"/api/jobs/{cancelled}/cancel",
                    headers=headers,
                    json={"idempotencyKey": "cancel"},
                ),
                200,
            )
            assert cancelled_job["status"] == "cancelled"

            queue = PostgresMaterialJobs(runtime.sessions)
            job_id = await enqueue("retryable")
            ctx = await queue.claim("first-worker")
            assert ctx.job_id == job_id
            await queue.finish_failed(
                ctx,
                WorkflowFailed(
                    status="failed",
                    result=None,
                    error=WorkflowError(
                        code="MODEL_UNAVAILABLE",
                        stage="generate_tasks",
                        message="Fixture overload.",
                        details={"retry_after_seconds": 60},
                        retryable=True,
                    ),
                ),
            )
            job_path = f"/api/jobs/{job_id}"
            failed = _assert_status(await owner.get(job_path), 200)
            assert failed["status"] == "failed" and failed["canRetry"]
            assert (
                _assert_status(
                    await owner.post(
                        f"{job_path}/retry",
                        headers=headers,
                        json={"idempotencyKey": "retry"},
                    ),
                    202,
                )["jobId"]
                == job_id
            )

            async with runtime.sessions.begin() as database:
                job = await database.get(JobRow, job_id)
                job.available_at = datetime.now(UTC) - timedelta(seconds=1)
            replaced = await queue.claim("second-worker")
            assert replaced.generation > ctx.generation and replaced.attempt == 2
            async with runtime.sessions.begin() as database:
                slot = await database.scalar(select(AiSlotRow).where(AiSlotRow.job_id == job_id))
                job = await database.get(JobRow, job_id)
                slot.lease_expires_at = job.lease_expires_at = datetime.now(UTC) - timedelta(
                    seconds=1
                )
            final = await queue.claim("third-worker")
            processing = PostgresPlanProcessing(queue)
            with pytest.raises(ContractError) as expired:
                await processing.check_job(replaced)
            assert expired.value.code == "INPUT_CHANGED"
            assert final.attempt == 3 and final.generation > replaced.generation
            await execute_plan_job(queue, final, processing, FixturePlanner(queue), TestEmbedding())
            job = _assert_status(await owner.get(job_path), 200)
            assert job["status"] == "succeeded"
            draft_path = f"/api/plan-drafts/{job['result']['draftId']}"
            draft = _assert_status(await owner.get(draft_path), 200)
            chunk_id = draft["tasks"][0]["sourceRefs"][0]["chunkId"]
            async with runtime.sessions.begin() as database:
                chunk = await database.get(MaterialChunkRow, chunk_id)
                chunk.valid = False
            conflict = _assert_status(
                await owner.post(
                    f"{draft_path}/confirm",
                    headers=headers,
                    json={
                        "revision": draft["revision"],
                        "idempotencyKey": "changed_source",
                    },
                ),
                409,
            )
            assert conflict["error"]["code"] == "SCHEDULE_CONFLICT"
            assert _assert_status(await owner.get("/api/plans/current"), 200)["plan"] is None

            revoked_id = await enqueue("revoked")
            revoke = await owner.delete(f"/api/model-consents/{consent}", headers=headers)
            assert revoke.status_code == 204, revoke.text
            revoked = await queue.claim("revoked-worker")
            assert revoked.job_id == revoked_id
            await execute_plan_job(
                queue, revoked, processing, FixturePlanner(queue), TestEmbedding()
            )
            result = _assert_status(await owner.get(f"/api/jobs/{revoked_id}"), 200)
            assert result["status"] == "failed"
            assert result["error"]["code"] == "MODEL_CONSENT_REVOKED"
            assert (await other.get(draft_path)).status_code == 404

    asyncio.run(exercise())
