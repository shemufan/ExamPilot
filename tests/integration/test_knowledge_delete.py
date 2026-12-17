import asyncio
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from test_assessments import _consent, _paper, _seed_sources
from test_job_lifecycle import _setup
from test_job_lifecycle import database_url as isolated_database_url

from app.infrastructure.db.models.material import MaterialRow
from app.infrastructure.db.models.material_result import (
    KnowledgePointRow,
    KnowledgeSourceRow,
    MaterialChunkRow,
)

pytestmark = pytest.mark.integration
database_url = isolated_database_url


def test_delete_knowledge_preserves_questions_and_other_points(database_url, tmp_path):
    async def exercise():
        async with _setup(database_url, tmp_path) as setup:
            runtime, owner, other, headers, foreign, course_id, _ = setup
            points, chunks = await _seed_sources(runtime, course_id)
            payload = {
                "kind": "diagnostic",
                "questionCount": 2,
                "consentId": await _consent(owner, headers, course_id),
                "idempotencyKey": "delete_point_test",
            }
            paper, questions, _ = await _paper(runtime, owner, headers, course_id, payload)
            path = f"/api/knowledge-points/{points[0]}"
            course = f"/api/courses/{course_id}"
            match = {"If-Match": '"1"'}
            before = (await owner.get("/api/overview")).json()["inputRevision"]
            assert (await other.delete(path, headers=foreign | match)).status_code == 404
            stale = await owner.delete(path, headers=headers | {"If-Match": '"2"'})
            assert stale.status_code == 409
            assert (await owner.delete(path, headers=headers | match)).status_code == 204
            assert (await owner.delete(path, headers=headers | match)).status_code == 404
            assert (await owner.get("/api/overview")).json()["inputRevision"] == before + 1
            async with runtime.sessions.begin() as db:
                assert await db.get(KnowledgePointRow, points[0]) is None
                assert await db.get(MaterialChunkRow, chunks[0]) is not None
            items = (await owner.get(f"{course}/knowledge-points")).json()["items"]
            assert [p["id"] for p in items] == points[1:]
            assert (await owner.get(paper)).json()["questions"] == questions
            body = {
                "answers": [{"questionId": q["id"], "optionId": "B"} for q in questions],
                "idempotencyKey": "submit_after_deletion",
            }
            await owner.post(f"{paper}/submissions", headers=headers, json=body)
            results = (await owner.get(f"{paper}/results")).json()
            assert results["correctCount"] == 2
            assert [p["knowledgePointId"] for p in results["masteryUpdates"]] == points[1:]
            retry = await owner.post(
                f"{paper}/retakes", headers=headers, json={"idempotencyKey": "retake_live_point"}
            )
            assert retry.status_code == 200, retry.text
            retake = (await owner.get(f"/api/assessments/{retry.json()['id']}")).json()
            assert [q["knowledgePointId"] for q in retake["questions"]] == points[1:]
            path = f"/api/knowledge-points/{points[1]}"
            assert (await owner.delete(path, headers=headers | match)).status_code == 204
            results = (await owner.get(f"{paper}/results")).json()
            assert results["correctCount"] == 2 and results["masteryUpdates"] == []

    asyncio.run(exercise())


def test_delete_material_keeps_manual_and_shared_points(database_url, tmp_path, monkeypatch):
    monkeypatch.setenv("DELETE_PREVIEW_SIGNING_KEY", "x" * 64)

    async def exercise():
        async with _setup(database_url, tmp_path) as setup:
            runtime, owner, _, headers, _, course_id, _ = setup
            points, chunks = await _seed_sources(runtime, course_id)
            manual, other, other_chunk = (str(uuid4()) for _ in range(3))
            async with runtime.sessions.begin() as db:
                original = await db.get(
                    MaterialRow, (await db.get(MaterialChunkRow, chunks[0])).material_id
                )
                path = f"/api/materials/{original.id}"
                db.add(
                    MaterialRow(
                        id=other,
                        user_id=original.user_id,
                        course_id=course_id,
                        file_name="other.pdf",
                        sha256=bytes([1]) * 32,
                        size_bytes=100,
                        page_count=1,
                        status="ready",
                        revision=1,
                        unparsed_pages=[],
                        created_at=datetime.now(UTC),
                    )
                )
                db.add(
                    KnowledgePointRow(
                        id=manual,
                        course_id=course_id,
                        normalized_key="manual",
                        title="Manual",
                        chapter="Unit",
                        description="Keep",
                        revision=1,
                        included=True,
                        origin="manual",
                    )
                )
                await db.flush()
                db.add(
                    MaterialChunkRow(
                        id=other_chunk,
                        material_id=other,
                        page=1,
                        ordinal=1,
                        text="Evidence",
                        valid=True,
                    )
                )
                db.add(
                    KnowledgeSourceRow(knowledge_point_id=manual, chunk_id=chunks[0], current=True)
                )

            async def preview():
                result = await owner.get(f"{path}/delete-preview")
                assert result.status_code == 200, result.text
                return headers | {
                    "X-Delete-Token": result.json()["deleteToken"],
                    "Idempotency-Key": str(uuid4()),
                }

            stale = await preview()
            async with runtime.sessions.begin() as db:
                db.add(
                    KnowledgeSourceRow(
                        knowledge_point_id=points[1], chunk_id=other_chunk, current=True
                    )
                )
            assert (await owner.delete(path, headers=stale)).status_code == 409
            deleted = await owner.delete(path, headers=await preview())
            assert deleted.status_code == 200, deleted.text
            response = await owner.get(f"/api/courses/{course_id}/knowledge-points")
            items = {p["id"]: p for p in response.json()["items"]}
            assert set(items) == {manual, points[1]}
            assert items[manual]["sources"] == []
            assert items[points[1]]["revision"] == 2
            assert [s["materialId"] for s in items[points[1]]["sources"]] == [other]

    asyncio.run(exercise())
