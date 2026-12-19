import asyncio
from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pytest
from test_job_lifecycle import _setup, _upload
from test_job_lifecycle import database_url as isolated_database_url
from test_plan_lifecycle import _assert_status, _run_plan, _world

from app.infrastructure.db.repositories import overview as overview_repository
from app.infrastructure.db.repositories.material_jobs import PostgresMaterialJobs

pytestmark = pytest.mark.integration
database_url = isolated_database_url


def test_overview_requires_session_and_only_shows_owned_unfinished_jobs(database_url, tmp_path):
    async def exercise():
        async with _setup(database_url, tmp_path) as (
            runtime,
            owner,
            other,
            headers,
            _,
            course_id,
            material_consent,
        ):
            unsigned = owner.build_request("GET", "/api/overview")
            del unsigned.headers["cookie"]
            failure = _assert_status(await owner.send(unsigned), 401)
            assert failure["error"]["code"] == "UNAUTHENTICATED"

            empty = _assert_status(await other.get("/api/overview"), 200)
            assert empty["currentPlan"] is None
            assert (
                empty["courses"] == empty["todayTasks"] == empty["progress"] == empty["jobs"] == []
            )
            assert empty["inputRevision"] == 1

            running = await _upload(owner, headers, course_id, material_consent, "overview-running")
            queue = PostgresMaterialJobs(runtime.sessions)
            ctx = await queue.claim("overview-worker")
            assert ctx.job_id == running["jobId"]
            pending = await _upload(owner, headers, course_id, material_consent, "overview-pending")
            cancelled = await _upload(
                owner, headers, course_id, material_consent, "overview-cancelled"
            )
            _assert_status(
                await owner.post(
                    f"/api/jobs/{cancelled['jobId']}/cancel",
                    headers=headers,
                    json={"idempotencyKey": "overview_cancel"},
                ),
                200,
            )

            response = await owner.get("/api/overview")
            body = _assert_status(response, 200)
            assert response.headers["Cache-Control"] == "private, no-store"
            assert response.headers["X-Request-Id"]
            assert [course["id"] for course in body["courses"]] == [course_id]
            assert body["currentPlan"] is None and body["todayTasks"] == []
            assert [(job["jobId"], job["status"]) for job in body["jobs"]] == [
                (pending["jobId"], "pending"),
                (running["jobId"], "running"),
            ]
            summary = body["progress"][0]
            assert summary["courseId"] == course_id
            assert summary["completionPercent"] is summary["meanMeasuredScore"] is None
            assert _assert_status(await other.get("/api/overview"), 200)["jobs"] == []

    asyncio.run(exercise())


def test_overview_uses_the_users_day_and_current_plan_progress(database_url, tmp_path, monkeypatch):
    async def exercise():
        async with _setup(database_url, tmp_path) as (
            runtime,
            owner,
            other,
            headers,
            _,
            first_course,
            _,
        ):
            courses, availability, consent = await _world(runtime, owner, headers, first_course)
            zone = ZoneInfo("Pacific/Kiritimati")
            today = datetime.now(zone).date() + timedelta(days=2)
            yesterday = today - timedelta(days=1)
            midnight = datetime.combine(today, time.min, zone)
            _assert_status(
                await owner.put(
                    "/api/availability",
                    headers=headers,
                    json={
                        **availability,
                        "revision": 1,
                        "timezone": zone.key,
                        "planningStartAt": (midnight - timedelta(hours=1)).isoformat(),
                        "weeklySlots": [],
                        "dateOverrides": [
                            {
                                "date": yesterday.isoformat(),
                                "slots": [{"start": "23:00", "end": "24:00"}],
                            },
                            {
                                "date": today.isoformat(),
                                "slots": [{"start": "00:00", "end": "01:00"}],
                            },
                        ],
                    },
                ),
                200,
            )
            draft_path = await _run_plan(
                runtime,
                owner,
                other,
                headers,
                {
                    "mode": "initial",
                    "courseIds": courses,
                    "basePlanVersionId": None,
                    "consentId": consent,
                    "userInstruction": "关闭自动休息",
                    "idempotencyKey": "overview_plan",
                },
            )
            draft = _assert_status(await owner.get(draft_path), 200)
            assert _assert_status(await owner.get("/api/overview"), 200)["currentPlan"] is None
            first, crossing, third, last = draft["tasks"]
            edited = _assert_status(
                await owner.patch(
                    draft_path,
                    headers=headers,
                    json={
                        "revision": draft["revision"],
                        "idempotencyKey": "overview_cross_midnight",
                        "taskEdits": [
                            {"taskKey": crossing["taskKey"], "estimatedMinutes": 45},
                            {"taskKey": last["taskKey"], "estimatedMinutes": 15},
                        ],
                    },
                ),
                200,
            )
            confirmed = _assert_status(
                await owner.post(
                    f"{draft_path}/confirm",
                    headers=headers,
                    json={
                        "revision": edited["revision"],
                        "idempotencyKey": "overview_confirm",
                    },
                ),
                200,
            )["plan"]
            yesterday_only = [
                task
                for task in confirmed["tasks"]
                if datetime.fromisoformat(task["endAt"]).astimezone(zone) <= midnight
            ]
            expected_today = [
                task
                for task in confirmed["tasks"]
                if datetime.fromisoformat(task["endAt"]).astimezone(zone) > midnight
            ]
            assert yesterday_only and expected_today
            crossing_task = next(
                task
                for task in expected_today
                if datetime.fromisoformat(task["startAt"]).astimezone(zone) < midnight
            )
            updated = _assert_status(
                await owner.patch(
                    f"/api/plans/current/tasks/{crossing_task['taskKey']}/progress",
                    headers=headers,
                    json={
                        "planVersionId": confirmed["id"],
                        "progressRevision": crossing_task["progressRevision"],
                        "status": "completed",
                        "remainingMinutes": 0,
                        "idempotencyKey": "overview_done",
                    },
                ),
                200,
            )

            frozen_time = (midnight + timedelta(minutes=5)).astimezone(UTC)
            lock_active_session = overview_repository.lock_active_session

            async def lock_session_at_test_time(database, token_hash):
                session, _ = await lock_active_session(database, token_hash)
                return session, frozen_time

            monkeypatch.setattr(
                overview_repository, "lock_active_session", lock_session_at_test_time
            )
            body = _assert_status(await owner.get("/api/overview"), 200)
            assert body["today"] == today.isoformat() != frozen_time.date().isoformat()
            assert body["inputRevision"] == updated["inputRevision"]
            assert body["currentPlan"] == {
                key: value for key, value in confirmed.items() if key != "tasks"
            }
            today_keys = {task["taskKey"] for task in body["todayTasks"]}
            assert all(task["taskKey"] not in today_keys for task in yesterday_only)
            assert [task["taskKey"] for task in body["todayTasks"]] == [
                task["taskKey"] for task in expected_today
            ]
            assert (
                next(
                    task
                    for task in body["todayTasks"]
                    if task["taskKey"] == crossing_task["taskKey"]
                )["status"]
                == "completed"
            )
            assert body["courses"] == _assert_status(await owner.get("/api/courses"), 200)["items"]
            assert (
                body["progress"] == _assert_status(await owner.get("/api/progress"), 200)["items"]
            )
            assert body["jobs"] == []

    asyncio.run(exercise())
