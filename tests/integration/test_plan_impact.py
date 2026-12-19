import asyncio
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from test_job_lifecycle import _setup
from test_job_lifecycle import database_url as isolated_database_url
from test_plan_lifecycle import _assert_status, _run_plan, _world

from app.infrastructure.db.models.course import CourseRow
from app.infrastructure.db.models.material import MaterialRow
from app.infrastructure.db.models.material_result import KnowledgeSourceRow, MaterialChunkRow

pytestmark = pytest.mark.integration
database_url = isolated_database_url


def _impact(keys):
    return {
        "reviewSuggested": bool(keys),
        "affectedTaskKeys": sorted(keys),
        "reasons": ["PLANNING_INPUT_CHANGED"] if keys else [],
    }


async def _publish_plan(runtime, owner, other, headers, courses, consent):
    path = await _run_plan(
        runtime,
        owner,
        other,
        headers,
        {
            "mode": "initial",
            "courseIds": courses,
            "basePlanVersionId": None,
            "consentId": consent,
            "idempotencyKey": "impact_plan",
        },
    )
    draft = _assert_status(await owner.get(path), 200)
    return _assert_status(
        await owner.post(
            f"{path}/confirm",
            headers=headers,
            json={
                "revision": draft["revision"],
                "idempotencyKey": "confirm_impact_fixture",
            },
        ),
        200,
    )["plan"]


async def _complete_task(client, headers, version, task):
    return _assert_status(
        await client.patch(
            f"/api/plans/current/tasks/{task['taskKey']}/progress",
            headers=headers,
            json={
                "planVersionId": version["id"],
                "progressRevision": task["progressRevision"],
                "status": "completed",
                "remainingMinutes": 0,
                "idempotencyKey": "done_before_impact",
            },
        ),
        200,
    )


def _timing(version):
    return {task["taskKey"]: (task["startAt"], task["endAt"]) for task in version["tasks"]}


@pytest.mark.parametrize("started", [False, True])
def test_undo_completion_restores_progress(database_url, tmp_path, started):
    async def exercise():
        async with _setup(database_url, tmp_path) as setup:
            runtime, owner, other, headers, _, course, _ = setup
            courses, _, consent = await _world(runtime, owner, headers, course)
            plan = await _publish_plan(runtime, owner, other, headers, courses, consent)
            task = plan["tasks"][0]
            path = f"/api/plans/current/tasks/{task['taskKey']}/progress"

            async def change(target, key, expected=200):
                result = await owner.patch(
                    path,
                    headers=headers,
                    json={"planVersionId": plan["id"], "idempotencyKey": key, **target},
                )
                return _assert_status(result, expected)

            if started:
                task = (
                    await change(
                        {
                            "progressRevision": task["progressRevision"],
                            "status": "in_progress",
                            "remainingMinutes": 13,
                        },
                        "start_task",
                    )
                )["task"]
            done = (await _complete_task(owner, headers, plan, task))["task"]
            prior = {"status": task["status"], "remainingMinutes": task["remainingMinutes"]}
            assert done["undoCompletion"] == prior
            loaded = _assert_status(await owner.get("/api/plans/current"), 200)["plan"]
            assert loaded["tasks"][0]["undoCompletion"] == prior
            undo = {"progressRevision": done["progressRevision"], **prior}
            await change(dict(undo, progressRevision=task["progressRevision"]), "old_progress", 409)
            await change(dict(undo, remainingMinutes=1), "bad_minutes", 422)
            result = await change(undo, "restore_task")
            assert result == await change(undo, "restore_task")
            restored = result["task"]
            assert restored["progressRevision"] == done["progressRevision"] + 1
            assert "undoCompletion" not in restored
            assert all(restored[key] == value for key, value in prior.items())
            assert (
                _assert_status(await owner.get("/api/plans/current"), 200)["plan"]["tasks"][0]
                == restored
            )
            progress = _assert_status(
                await owner.get("/api/progress", params={"courseId": task["courseId"]}), 200
            )
            assert progress["items"][0]["completionPercent"] == 0
            again = await change(
                {
                    "progressRevision": restored["progressRevision"],
                    "status": "completed",
                    "remainingMinutes": 0,
                },
                "finish_again",
            )
            assert again["task"]["undoCompletion"] == prior

    asyncio.run(exercise())


def test_availability_reports_only_conflicts_added_by_the_write(database_url, tmp_path):
    async def exercise():
        async with _setup(database_url, tmp_path) as (
            runtime,
            owner,
            other,
            headers,
            other_headers,
            course,
            _,
        ):
            courses, availability, consent = await _world(runtime, owner, headers, course)
            version = await _publish_plan(runtime, owner, other, headers, courses, consent)
            completed, affected, *_ = version["tasks"]
            await _complete_task(owner, headers, version, completed)
            plan_date = datetime.fromisoformat(affected["startAt"]).date()
            day_pending = {
                task["taskKey"]
                for task in version["tasks"]
                if task["taskKey"] != completed["taskKey"]
                and datetime.fromisoformat(task["startAt"]).date() == plan_date
            }
            expected_affected = sorted(
                task["taskKey"]
                for task in version["tasks"]
                if task["taskKey"] != completed["taskKey"]
                and (
                    task["taskKey"] in day_pending
                    or any(dep in day_pending for dep in task.get("dependencyTaskKeys", []))
                )
            )
            excluded_slot = {
                "date": plan_date.isoformat(),
                "slots": [],
            }
            restrictive = {**availability, "revision": 1, "dateOverrides": [excluded_slot]}
            narrowed = _assert_status(
                await owner.put("/api/availability", headers=headers, json=restrictive), 200
            )
            assert narrowed["planImpact"] == _impact(expected_affected)
            unchanged = _assert_status(
                await owner.put(
                    "/api/availability",
                    headers=headers,
                    json={
                        **restrictive,
                        "revision": narrowed["availability"]["revision"],
                    },
                ),
                200,
            )
            assert unchanged["inputRevision"] == narrowed["inputRevision"]
            assert unchanged["planImpact"] == _impact([])

            # Persist a different configuration while leaving the existing conflict intact.
            last_task_date = max(
                datetime.fromisoformat(task["startAt"]).date() for task in version["tasks"]
            )
            unrelated = {
                "date": (last_task_date + timedelta(days=1)).isoformat(),
                "slots": [],
            }
            later_day = _assert_status(
                await owner.put(
                    "/api/availability",
                    headers=headers,
                    json={
                        **restrictive,
                        "revision": unchanged["availability"]["revision"],
                        "dateOverrides": [excluded_slot, unrelated],
                    },
                ),
                200,
            )
            assert later_day["inputRevision"] == narrowed["inputRevision"] + 1
            assert later_day["planImpact"] == _impact([])

            cap = _assert_status(
                await owner.put(
                    "/api/availability",
                    headers=headers,
                    json={
                        **restrictive,
                        "revision": later_day["availability"]["revision"],
                        "dailyLimitMinutes": 5,
                    },
                ),
                200,
            )
            assert cap["planImpact"] == _impact([task["taskKey"] for task in version["tasks"][1:]])
            restored = _assert_status(
                await owner.put(
                    "/api/availability",
                    headers=headers,
                    json={
                        **availability,
                        "revision": cap["availability"]["revision"],
                    },
                ),
                200,
            )
            assert restored["planImpact"] == _impact([])
            current = _assert_status(await owner.get("/api/plans/current"), 200)["plan"]
            assert current["id"] == version["id"]
            assert _timing(current) == _timing(version)
            assert {task["executionState"] for task in current["tasks"]} == {"valid"}

            isolated = _assert_status(
                await other.put(
                    "/api/availability",
                    headers=other_headers,
                    json={
                        **restrictive,
                        "revision": 0,
                    },
                ),
                200,
            )
            assert isolated["planImpact"] == _impact([])

    asyncio.run(exercise())


def test_course_delete_impact_invalidates_preview_after_task_completion(database_url, tmp_path):
    async def exercise():
        async with _setup(database_url, tmp_path) as (
            runtime,
            owner,
            other,
            headers,
            _,
            course,
            _,
        ):
            courses, _, consent = await _world(runtime, owner, headers, course)
            version = await _publish_plan(runtime, owner, other, headers, courses, consent)
            course_tasks = [task for task in version["tasks"] if task["courseId"] == course]
            completed, *pending = course_tasks
            assert pending
            pending_keys = sorted(task["taskKey"] for task in pending)
            path = f"/api/courses/{course}"
            preview_path = f"{path}/delete-preview"
            preview = _assert_status(await owner.get(preview_path), 200)
            assert preview["affectedTaskKeys"] == sorted(task["taskKey"] for task in course_tasks)
            assert preview["counts"]["affectedTasks"] == len(course_tasks)
            assert (await other.get(preview_path)).status_code == 404

            await _complete_task(owner, headers, version, completed)
            stale = _assert_status(
                await owner.delete(
                    path,
                    headers={
                        **headers,
                        "X-Delete-Token": preview["deleteToken"],
                        "Idempotency-Key": "delete_course_stale",
                    },
                ),
                409,
            )
            assert stale["error"]["code"] == "DELETE_PREVIEW_STALE"
            assert (await owner.get(path)).status_code == 200

            refreshed = _assert_status(await owner.get(preview_path), 200)
            assert refreshed["counts"]["affectedTasks"] == len(pending)
            assert refreshed["affectedTaskKeys"] == pending_keys
            confirmation = {
                **headers,
                "X-Delete-Token": refreshed["deleteToken"],
                "Idempotency-Key": "delete_course_fresh",
            }
            removed = _assert_status(await owner.delete(path, headers=confirmation), 200)
            assert removed["counts"] == refreshed["counts"]
            assert removed["planImpact"] == _impact(pending_keys)
            assert _assert_status(await owner.delete(path, headers=confirmation), 200) == removed
            current = _assert_status(await owner.get("/api/plans/current"), 200)["plan"]
            assert current["id"] == version["id"] and _timing(current) == _timing(version)
            after = {task["taskKey"]: task for task in current["tasks"]}
            assert after[completed["taskKey"]]["status"] == "completed"
            assert all(
                after[task["taskKey"]]["executionState"] == "unavailable" for task in pending
            )

    asyncio.run(exercise())


async def _add_independent_source(runtime, course_id, knowledge_point_id):
    material_id = str(uuid4())
    chunk_id = str(uuid4())
    async with runtime.sessions.begin() as database:
        course = await database.get(CourseRow, course_id)
        database.add(
            MaterialRow(
                id=material_id,
                user_id=course.user_id,
                course_id=course_id,
                file_name="alternative.pdf",
                sha256=bytes([1]) * 32,
                size_bytes=100,
                page_count=1,
                status="ready",
                revision=1,
                unparsed_pages=[],
                created_at=datetime.now(UTC),
            )
        )
        await database.flush()
        database.add(
            MaterialChunkRow(
                id=chunk_id,
                material_id=material_id,
                page=1,
                ordinal=1,
                text="Alternative fixture text.",
                embedding=[1.0] + [0.0] * 383,
                valid=True,
            )
        )
        await database.flush()
        database.add(
            KnowledgeSourceRow(
                knowledge_point_id=knowledge_point_id,
                chunk_id=chunk_id,
                current=True,
            )
        )
    return material_id


def test_material_delete_reports_lost_references_and_retains_alternatives(database_url, tmp_path):
    async def exercise():
        async with _setup(database_url, tmp_path) as (
            runtime,
            owner,
            other,
            headers,
            other_headers,
            course,
            _,
        ):
            courses, _, consent = await _world(runtime, owner, headers, course)
            points = _assert_status(
                await owner.get(f"/api/courses/{course}/knowledge-points"), 200
            )["items"]
            with_alternative, without_alternative = points
            original = with_alternative["sources"][0]["materialId"]
            alternative = await _add_independent_source(runtime, course, with_alternative["id"])
            path = f"/api/materials/{original}"
            before_plan = _assert_status(await owner.get(f"{path}/delete-preview"), 200)
            assert before_plan["affectedTaskKeys"] == []

            version = await _publish_plan(runtime, owner, other, headers, courses, consent)
            keys = [task["taskKey"] for task in version["tasks"] if task["courseId"] == course]
            old_confirmation = {
                **headers,
                "X-Delete-Token": before_plan["deleteToken"],
                "Idempotency-Key": "delete_material_old",
            }
            stale = _assert_status(await owner.delete(path, headers=old_confirmation), 409)
            assert stale["error"]["code"] == "DELETE_PREVIEW_STALE"
            preview = _assert_status(await owner.get(f"{path}/delete-preview"), 200)
            assert preview["counts"]["affectedTasks"] == len(keys)
            assert len(keys) >= 2
            assert preview["affectedTaskKeys"] == sorted(keys)
            assert (await other.get(f"{path}/delete-preview")).status_code == 404

            confirmation = {
                "X-Delete-Token": preview["deleteToken"],
                "Idempotency-Key": "delete_material_fresh",
            }
            denied = await other.delete(path, headers={**other_headers, **confirmation})
            assert denied.status_code == 404
            removed = _assert_status(
                await owner.delete(path, headers={**headers, **confirmation}), 200
            )
            assert removed["counts"] == preview["counts"]
            assert removed["planImpact"] == _impact(keys)
            assert (
                _assert_status(await owner.delete(path, headers={**headers, **confirmation}), 200)
                == removed
            )

            current = _assert_status(await owner.get("/api/plans/current"), 200)["plan"]
            assert current["id"] == version["id"] and _timing(current) == _timing(version)
            after = {
                task["knowledgePointIds"][0]: task
                for task in current["tasks"]
                if task["courseId"] == course
            }
            retained = after[with_alternative["id"]]
            assert retained["executionState"] == "valid"
            assert {ref["materialId"]: ref["valid"] for ref in retained["sourceRefs"]} == {
                original: False,
                alternative: True,
            }
            blocked = after[without_alternative["id"]]
            assert blocked["executionState"] == "unavailable"
            assert "SOURCE_UNAVAILABLE" in blocked["executionReasons"]

    asyncio.run(exercise())
