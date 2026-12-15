import asyncio

import pytest
from test_assessments import _consent, _paper, _seed_sources
from test_job_lifecycle import _setup
from test_job_lifecycle import database_url as isolated_database_url

from app.infrastructure.db.models.material_result import KnowledgePointRow, MaterialChunkRow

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
            path = f"/api/knowledge-points/{points[1]}"
            assert (await owner.delete(path, headers=headers | match)).status_code == 204
            results = (await owner.get(f"{paper}/results")).json()
            assert results["correctCount"] == 2 and results["masteryUpdates"] == []

    asyncio.run(exercise())
