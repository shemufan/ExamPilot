import asyncio
from uuid import uuid4

import pytest
from sqlalchemy import select
from test_assessments import _seed_sources
from test_job_lifecycle import _setup
from test_job_lifecycle import database_url as isolated_database_url
from test_plan_lifecycle import _assert_status, _run_plan, _world

from app.application.errors import ContractError
from app.infrastructure.db.models.material_result import KnowledgeEditRow, MaterialChunkRow
from app.infrastructure.db.repositories import courses as course_repository

pytestmark = pytest.mark.integration
database_url = isolated_database_url


async def _knowledge_by_id(client, course_id):
    response = _assert_status(await client.get(f"/api/courses/{course_id}/knowledge-points"), 200)
    return {point["id"]: point for point in response["items"]}


async def _course(client, headers, key):
    body = _assert_status(
        await client.post(
            "/api/courses",
            headers=headers,
            json={"name": key, "examAt": None, "idempotencyKey": key},
        ),
        201,
    )
    return body["id"]


def test_course_scope_checks_sources_and_preserves_atomic_revisions(
    database_url, tmp_path, monkeypatch
):
    async def exercise():
        async with _setup(database_url, tmp_path) as (
            runtime,
            client,
            other,
            headers,
            other_headers,
            course_id,
            _,
        ):
            points, chunks = await _seed_sources(runtime, course_id)
            second_course = await _course(client, headers, "same_owner")
            same_owner_points, _ = await _seed_sources(runtime, second_course)
            foreign_course = await _course(other, other_headers, "foreign")
            foreign_points, _ = await _seed_sources(runtime, foreign_course)
            manual = _assert_status(
                await client.post(
                    f"/api/courses/{course_id}/knowledge-points",
                    headers=headers,
                    json={
                        "title": "人工复习提纲",
                        "chapter": "复习",
                        "included": False,
                        "sourceChunkIds": [],
                        "idempotencyKey": "manual_scope",
                    },
                ),
                201,
            )
            assert manual["origin"] == "manual" and not manual["eligibleForAssessment"]
            async with runtime.sessions.begin() as database:
                invalidated = await database.get(MaterialChunkRow, chunks[1])
                invalidated.valid = False

            path = f"/api/courses/{course_id}"
            before_course = _assert_status(await client.get(path), 200)
            revision = before_course["revision"]
            before_points = await _knowledge_by_id(client, course_id)
            before_input_revision = _assert_status(await client.get("/api/overview"), 200)[
                "inputRevision"
            ]
            for invalid_id in (same_owner_points[0], foreign_points[0], str(uuid4()), points[1]):
                invalid = _assert_status(
                    await client.patch(
                        path,
                        headers=headers,
                        json={
                            "revision": revision,
                            "description": "不能部分保存",
                            "includedKnowledgePointIds": [points[0], invalid_id],
                        },
                    ),
                    422,
                )
                assert invalid["error"]["code"] == "INVALID_INPUT"
                assert invalid["error"]["details"] == {"field": "includedKnowledgePointIds"}
            assert _assert_status(await client.get(path), 200) == before_course
            assert (await _knowledge_by_id(client, course_id)) == before_points

            selection = [manual["id"], points[0]]
            result = _assert_status(
                await client.patch(
                    path,
                    headers=headers,
                    json={
                        "revision": revision,
                        "description": "更新后的课程描述",
                        "priority": 5,
                        "includedKnowledgePointIds": selection,
                    },
                ),
                200,
            )
            assert result["course"]["revision"] == revision + 1
            assert result["course"]["description"] == "更新后的课程描述"
            assert result["course"]["priority"] == 5
            assert result["inputRevision"] == before_input_revision + 1
            assert result["planImpact"] == {
                "reviewSuggested": False,
                "affectedTaskKeys": [],
                "reasons": [],
            }
            saved = await _knowledge_by_id(client, course_id)
            assert {key for key, point in saved.items() if point["included"]} == set(selection)
            assert saved[points[0]]["revision"] == before_points[points[0]]["revision"]
            for key in (points[1], manual["id"]):
                assert saved[key]["revision"] == before_points[key]["revision"] + 1

            repeated = _assert_status(
                await client.patch(
                    path,
                    headers=headers,
                    json={
                        "revision": result["course"]["revision"],
                        "includedKnowledgePointIds": selection[::-1],
                    },
                ),
                200,
            )
            assert repeated == result
            stale_point = _assert_status(
                await client.patch(
                    f"/api/knowledge-points/{manual['id']}",
                    headers=headers,
                    json={
                        "revision": manual["revision"],
                        "title": "不允许覆盖新的范围版本",
                    },
                ),
                409,
            )
            assert stale_point["error"]["code"] == "VERSION_CONFLICT"

            async def fail_after_writes(database, *_args):
                await database.flush()
                raise ContractError("SERVICE_UNAVAILABLE", "测试事务回滚。")

            with monkeypatch.context() as patch:
                patch.setattr(course_repository, "_course_plan_impact", fail_after_writes)
                failed = await client.patch(
                    path,
                    headers=headers,
                    json={
                        "revision": result["course"]["revision"],
                        "name": "回滚课程修改",
                        "includedKnowledgePointIds": [],
                    },
                )
                assert failed.status_code == 503, failed.text
            assert _assert_status(await client.get(path), 200) == result["course"]
            assert (
                _assert_status(await client.get("/api/overview"), 200)["inputRevision"]
                == result["inputRevision"]
            )
            assert (await _knowledge_by_id(client, course_id)) == saved
            async with runtime.sessions() as database:
                edits = await database.scalars(
                    select(KnowledgeEditRow).where(
                        KnowledgeEditRow.knowledge_point_id.in_([*points, manual["id"]])
                    )
                )
                audit = {item.knowledge_point_id: item for item in edits}
                assert set(audit) == {manual["id"], points[1]}
                assert audit[manual["id"]].before["included"] is False
                assert audit[manual["id"]].after["included"] is True
                removed = audit[points[1]]
                assert (
                    removed.before["source_chunk_ids"]
                    == removed.after["source_chunk_ids"]
                    == [chunks[1]]
                )
                assert removed.before["included"] is True and removed.after["included"] is False

            cleared = _assert_status(
                await client.patch(
                    path,
                    headers=headers,
                    json={
                        "revision": result["course"]["revision"],
                        "includedKnowledgePointIds": [],
                    },
                ),
                200,
            )
            assert cleared["course"]["revision"] == result["course"]["revision"] + 1
            assert cleared["inputRevision"] == result["inputRevision"] + 1
            assert all(
                not point["included"]
                for point in (await _knowledge_by_id(client, course_id)).values()
            )

    asyncio.run(exercise())


def test_scope_changes_flag_pending_tasks_and_preserve_the_active_plan(database_url, tmp_path):
    async def exercise():
        async with _setup(database_url, tmp_path) as (
            runtime,
            client,
            other,
            headers,
            _,
            course_id,
            _,
        ):
            courses, _, consent = await _world(runtime, client, headers, course_id)
            initial = {
                "mode": "initial",
                "courseIds": courses,
                "basePlanVersionId": None,
                "consentId": consent,
                "idempotencyKey": "scope_initial",
            }
            original_scope = {}
            for selected_course in courses:
                path = f"/api/courses/{selected_course}"
                points = await _knowledge_by_id(client, selected_course)
                course_revision = _assert_status(await client.get(path), 200)["revision"]
                cleared = _assert_status(
                    await client.patch(
                        path,
                        headers=headers,
                        json={"revision": course_revision, "includedKnowledgePointIds": []},
                    ),
                    200,
                )
                original_scope[path] = {
                    "revision": cleared["course"]["revision"],
                    "includedKnowledgePointIds": [
                        key for key, point in points.items() if point["included"]
                    ],
                }
            _assert_status(
                await client.post("/api/plan-drafts", headers=headers, json=initial), 422
            )
            assert _assert_status(await client.get("/api/plan-drafts"), 200)["total"] == 0
            for path, payload in original_scope.items():
                _assert_status(await client.patch(path, headers=headers, json=payload), 200)

            initial_url = await _run_plan(runtime, client, other, headers, initial)
            draft = _assert_status(await client.get(initial_url), 200)
            version = _assert_status(
                await client.post(
                    f"{initial_url}/confirm",
                    headers=headers,
                    json={
                        "revision": draft["revision"],
                        "idempotencyKey": "scope_confirm",
                    },
                ),
                200,
            )["plan"]
            course_tasks = [task for task in version["tasks"] if task["courseId"] == course_id]
            completed, *remaining = course_tasks
            assert remaining
            remaining_keys = sorted(task["taskKey"] for task in remaining)
            marked = _assert_status(
                await client.patch(
                    f"/api/plans/current/tasks/{completed['taskKey']}/progress",
                    headers=headers,
                    json={
                        "planVersionId": version["id"],
                        "progressRevision": completed["progressRevision"],
                        "status": "completed",
                        "remainingMinutes": 0,
                        "idempotencyKey": "scope_done",
                    },
                ),
                200,
            )
            manual = _assert_status(
                await client.post(
                    "/api/plan-drafts",
                    headers=headers,
                    json={
                        "mode": "manual_adjustment",
                        "courseIds": courses,
                        "basePlanVersionId": version["id"],
                        "consentId": None,
                        "idempotencyKey": "scope_manual",
                    },
                ),
                201,
            )
            course_url = f"/api/courses/{course_id}"
            before = _assert_status(await client.get(course_url), 200)
            replaced = _assert_status(
                await client.patch(
                    course_url,
                    headers=headers,
                    json={
                        "revision": before["revision"],
                        "includedKnowledgePointIds": [],
                    },
                ),
                200,
            )
            assert replaced["inputRevision"] == marked["inputRevision"] + 1
            assert replaced["planImpact"] == {
                "reviewSuggested": True,
                "affectedTaskKeys": remaining_keys,
                "reasons": ["PLANNING_INPUT_CHANGED"],
            }

            stale_path = f"/api/plan-drafts/{manual['draftId']}"
            stale = _assert_status(await client.get(stale_path), 200)
            assert stale["stale"] and not stale["canConfirm"]
            denied = _assert_status(
                await client.post(
                    f"{stale_path}/confirm",
                    headers=headers,
                    json={
                        "revision": manual["revision"],
                        "idempotencyKey": "scope_stale",
                    },
                ),
                409,
            )
            assert denied["error"]["code"] == "STALE_DRAFT"
            current = _assert_status(await client.get("/api/plans/current"), 200)["plan"]
            assert current["id"] == version["id"]
            current_slots = [
                (task["taskKey"], task["startAt"], task["endAt"]) for task in current["tasks"]
            ]
            published_slots = [
                (task["taskKey"], task["startAt"], task["endAt"]) for task in version["tasks"]
            ]
            assert current_slots == published_slots
            assert (
                next(task for task in current["tasks"] if task["taskKey"] == completed["taskKey"])[
                    "status"
                ]
                == "completed"
            )

            replan_url = await _run_plan(
                runtime,
                client,
                other,
                headers,
                {
                    **initial,
                    "mode": "replan",
                    "basePlanVersionId": version["id"],
                    "idempotencyKey": "scope_replan",
                },
            )
            replan = _assert_status(await client.get(replan_url), 200)
            assert all(task["courseId"] != course_id for task in replan["tasks"])
            removed = [item["taskKey"] for item in replan["diff"] if item["change"] == "removed"]
            assert sorted(removed) == remaining_keys

    asyncio.run(exercise())
