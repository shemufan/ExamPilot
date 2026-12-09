import asyncio
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from sqlalchemy import func, select
from test_job_lifecycle import _setup
from test_job_lifecycle import database_url as isolated_database_url

from app.infrastructure.db.models.course import CourseRow
from app.infrastructure.db.models.idempotency import IdempotencyRow
from app.infrastructure.db.models.material import MaterialRow
from app.infrastructure.db.models.material_note import MaterialNoteRow
from app.infrastructure.db.models.material_result import MaterialPageRow
from app.infrastructure.db.models.user import UserRow

pytestmark = pytest.mark.integration
database_url = isolated_database_url


async def _seed_material(runtime, course_id, status="ready"):
    material = uuid4()
    material_id = str(material)
    async with runtime.sessions.begin() as database:
        course = await database.get(CourseRow, course_id)
        database.add(
            MaterialRow(
                id=material_id,
                user_id=course.user_id,
                course_id=course_id,
                file_name="notes-fixture.pdf",
                sha256=material.bytes * 2,
                size_bytes=100,
                page_count=3,
                status=status,
                revision=1,
                unparsed_pages=[3] if status == "ready" else [],
                created_at=datetime.now(UTC),
            )
        )
        await database.flush()
        if status == "ready":
            database.add_all(
                [
                    MaterialPageRow(material_id=material_id, page=1, text="第一页独有引文。"),
                    MaterialPageRow(material_id=material_id, page=2, text="第二页独有引文。"),
                ]
            )
    return material_id


def _payload(key, *, page=1):
    quote = "第一页独有引文" if page == 1 else "第二页独有引文"
    return {"page": page, "quote": quote, "text": f"私有正文 {key}", "idempotencyKey": key}


async def _create(client, path, headers, payload):
    response = await client.post(path, headers=headers, json=payload)
    assert response.status_code == 201, response.text
    assert response.headers["Cache-Control"] == "private, no-store"
    return response.json()


def test_notes_source_idempotency_and_pagination(database_url, tmp_path):
    async def exercise():
        async with _setup(database_url, tmp_path) as setup:
            runtime, owner, other, headers, other_headers, course_id, _ = setup
            material_id = await _seed_material(runtime, course_id)
            path = f"/api/materials/{material_id}/notes"
            payload = _payload("first")
            assert (await owner.get(path)).json() == {"items": [], "total": 0}
            assert (await other.get(path)).status_code == 404
            assert (await other.post(path, headers=other_headers, json=payload)).status_code == 404
            assert (await owner.post(path, json=payload)).status_code == 403

            pending = await _seed_material(runtime, course_id, "pending")
            for source_path, invalid in (
                (path, payload | {"quote": "其他资料中的引文"}),
                (path, payload | {"page": 2}),
                (path, payload | {"page": 3}),
                (path, payload | {"page": 4}),
                (f"/api/materials/{pending}/notes", payload),
            ):
                response = await owner.post(source_path, headers=headers, json=invalid)
                assert response.status_code == 422, response.text
                assert response.json()["error"]["code"] == "INVALID_SOURCE"

            assert (
                await owner.post(path, headers=headers, json=payload | {"text": "含\x00空字节"})
            ).status_code == 422
            for params in ({"page": 0}, {"limit": 101}, {"offset": -1}):
                assert (await owner.get(path, params=params)).status_code == 422

            first, replay = await asyncio.gather(
                _create(owner, path, headers, payload), _create(owner, path, headers, payload)
            )
            assert first == replay
            assert first["revision"] == 1
            assert first["materialId"] == material_id
            assert (first["page"], first["quote"], first["text"]) == (
                1,
                payload["quote"],
                payload["text"],
            )
            conflict = await owner.post(path, headers=headers, json=payload | {"text": "不同正文"})
            assert conflict.status_code == 409
            assert conflict.json()["error"]["code"] == "IDEMPOTENCY_CONFLICT"

            another = await _create(owner, path, headers, _payload("other-on-page-one"))
            page_two = await _create(owner, path, headers, _payload("page-two", page=2))
            ordered = sorted(
                (first, another, page_two),
                key=lambda note: (
                    -datetime.fromisoformat(note["createdAt"]).timestamp(),
                    note["id"],
                ),
            )
            listing = await owner.get(path)
            assert listing.headers["Cache-Control"] == "private, no-store"
            assert listing.json() == {"items": ordered, "total": 3}
            filtered = [note for note in ordered if note["page"] == 1]
            assert (await owner.get(path, params={"page": 1, "limit": 1, "offset": 1})).json() == {
                "items": filtered[1:],
                "total": 2,
            }
            assert (await owner.get(path, params={"page": 2})).json() == {
                "items": [page_two],
                "total": 1,
            }
            assert (await owner.get(path, params={"offset": 100})).json() == {
                "items": [],
                "total": 3,
            }

    asyncio.run(exercise())


def test_notes_update_delete_versions_and_redact_creation_replay(database_url, tmp_path):
    async def exercise():
        async with _setup(database_url, tmp_path) as setup:
            runtime, owner, other, headers, other_headers, course_id, _ = setup
            material_id = await _seed_material(runtime, course_id)
            path = f"/api/materials/{material_id}/notes"
            payload = _payload("edit-and-delete")
            async with runtime.sessions() as database:
                course = await database.get(CourseRow, course_id)
                user_id = course.user_id
                input_revision = (await database.get(UserRow, user_id)).input_revision
            note = await _create(owner, path, headers, payload)
            note_path = f"/api/notes/{note['id']}"
            change = {"revision": 1, "text": "新正文"}
            assert (
                await other.patch(note_path, headers=other_headers, json=change)
            ).status_code == 404
            assert (
                await other.delete(note_path, headers=other_headers | {"If-Match": '"1"'})
            ).status_code == 404
            assert (await owner.patch(note_path, json=change)).status_code == 403
            assert (
                await owner.patch(note_path, headers=headers, json=change | {"quote": "改引文"})
            ).status_code == 422
            assert (
                await owner.patch(note_path, headers=headers, json=change | {"text": None})
            ).status_code == 422
            noop = await owner.patch(note_path, headers=headers, json={"revision": 1})
            assert noop.status_code == 200, noop.text
            assert noop.json() == note

            responses = await asyncio.gather(
                owner.patch(note_path, headers=headers, json=change),
                owner.patch(note_path, headers=headers, json=change | {"text": "另一版正文"}),
            )
            saved, stale = sorted(responses, key=lambda response: response.status_code)
            assert saved.status_code == 200, saved.text
            assert stale.status_code == 409
            assert stale.json()["error"]["code"] == "VERSION_CONFLICT"
            assert stale.json()["error"]["details"] == {"expectedRevision": 1, "currentRevision": 2}
            current = saved.json()
            assert current["text"] in {"新正文", "另一版正文"}
            assert current == note | {"revision": 2, "text": current["text"]}
            assert await _create(owner, path, headers, payload) == note

            for invalid_if_match in ("2", 'W/"2"', "*", '"2", "1"'):
                invalid = await owner.delete(
                    note_path, headers=headers | {"If-Match": invalid_if_match}
                )
                assert invalid.status_code == 422, invalid.text
            assert (await owner.delete(note_path, headers=headers)).status_code == 422
            duplicates = [
                ("X-CSRF-Token", headers["X-CSRF-Token"]),
                ("If-Match", '"2"'),
                ("If-Match", '"2"'),
            ]
            assert (await owner.delete(note_path, headers=duplicates)).status_code == 400
            assert (await owner.delete(note_path, headers={"If-Match": '"2"'})).status_code == 403
            stale_delete = await owner.delete(note_path, headers=headers | {"If-Match": '"1"'})
            assert stale_delete.status_code == 409
            assert stale_delete.json()["error"]["code"] == "VERSION_CONFLICT"

            deleted = await owner.delete(note_path, headers=headers | {"If-Match": '"2"'})
            assert deleted.status_code == 204, deleted.text
            assert deleted.content == b""
            assert (await owner.get(path)).json() == {"items": [], "total": 0}
            assert (await owner.post(path, headers=headers, json=payload)).status_code == 404
            assert (
                await owner.delete(note_path, headers=headers | {"If-Match": '"2"'})
            ).status_code == 404
            async with runtime.sessions() as database:
                assert await database.get(MaterialNoteRow, note["id"]) is None
                replay = await database.get(
                    IdempotencyRow, (user_id, "POST", path, payload["idempotencyKey"])
                )
                assert replay.status_code == 404
                assert replay.response_body == {}
                assert (await database.get(UserRow, user_id)).input_revision == input_revision

    asyncio.run(exercise())


@pytest.mark.parametrize("level", ["materials", "courses"])
def test_confirmed_parent_deletion_accounts_for_and_purges_notes(database_url, tmp_path, level):
    async def exercise():
        async with _setup(database_url, tmp_path) as setup:
            runtime, owner, _, headers, _, course_id, _ = setup
            material_id = await _seed_material(runtime, course_id)
            resource_id = material_id if level == "materials" else course_id
            parent_path = f"/api/{level}/{resource_id}"
            notes_path = f"/api/materials/{material_id}/notes"
            payload = _payload("first")
            first = await _create(owner, notes_path, headers, payload)
            before = await owner.get(f"{parent_path}/delete-preview")
            assert before.status_code == 200, before.text
            assert "将同时删除 1 条个人笔记。" in before.json()["warnings"]

            second = await _create(owner, notes_path, headers, _payload("second"))
            stale = await owner.delete(
                parent_path,
                headers=headers
                | {
                    "X-Delete-Token": before.json()["deleteToken"],
                    "Idempotency-Key": "stale-delete",
                },
            )
            assert stale.status_code == 409, stale.text
            assert stale.json()["error"]["code"] == "DELETE_PREVIEW_STALE"
            current = await owner.get(f"{parent_path}/delete-preview")
            assert current.status_code == 200, current.text
            assert "将同时删除 2 条个人笔记。" in current.json()["warnings"]

            confirmed = await owner.delete(
                parent_path,
                headers=headers
                | {
                    "X-Delete-Token": current.json()["deleteToken"],
                    "Idempotency-Key": "confirmed-delete",
                },
            )
            assert confirmed.status_code == 200, confirmed.text
            assert (await owner.get(notes_path)).status_code == 404
            assert (await owner.post(notes_path, headers=headers, json=payload)).status_code == 404
            for note in (first, second):
                note_path = f"/api/notes/{note['id']}"
                assert (
                    await owner.patch(
                        note_path, headers=headers, json={"revision": 1, "text": "新正文"}
                    )
                ).status_code == 404
                assert (
                    await owner.delete(note_path, headers=headers | {"If-Match": '"1"'})
                ).status_code == 404
            async with runtime.sessions() as database:
                assert await database.get(MaterialNoteRow, first["id"]) is None
                assert await database.get(MaterialNoteRow, second["id"]) is None
                replays = await database.scalar(
                    select(func.count())
                    .select_from(IdempotencyRow)
                    .where(IdempotencyRow.method == "POST", IdempotencyRow.path == notes_path)
                )
                assert replays == 0

    asyncio.run(exercise())
