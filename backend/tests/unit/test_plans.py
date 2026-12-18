import asyncio
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
import yaml
from pydantic import ValidationError

from app.application.ports.plans import PlanWrite
from app.application.schemas.api.generated import (
    PlanVersionActivateRequest,
    SourceRef,
    StudyTask,
)
from app.entrypoints.api.main import create_app
from app.entrypoints.api.routes.plans import PlanPatchBody
from app.infrastructure.db.models.plan import PlanVersionRow
from app.infrastructure.db.repositories import plans as plans_repo
from app.infrastructure.db.repositories.plan_data import Scope
from app.infrastructure.db.repositories.plans import PostgresPlans


def test_planning_endpoints_and_statuses_match_contract():
    contract = Path(__file__).resolve().parents[3] / "contracts" / "openapi.yaml"
    expected = yaml.safe_load(contract.read_text(encoding="utf-8"))["paths"]
    live = create_app().openapi()["paths"]
    operations = {f"api{number}" for number in range(40, 51)}
    verified = set()
    for path, methods in expected.items():
        for method, operation in methods.items():
            if isinstance(operation, dict) and operation.get("operationId") in operations:
                registered = live[path][method]
                assert registered["operationId"] == operation["operationId"]
                if "requestBody" in operation:
                    assert "requestBody" in registered
                assert {
                    code for code in operation["responses"] if code.startswith("2")
                } <= registered["responses"].keys()
                verified.add(registered["operationId"])
    assert verified == operations


def test_edit_distinguishes_omitted_and_null_fixed_start_and_checks_timestamp():
    fields = {"taskKey": "test_task", "priority": 4}
    base = {"revision": 1, "idempotencyKey": "fixture"}
    omitted = PlanPatchBody.model_validate({**base, "taskEdits": [fields]})
    cleared = PlanPatchBody.model_validate(
        {**base, "taskEdits": [{**fields, "fixedStartAt": None}]}
    )
    assert "fixed_start_at" not in omitted.task_edits[0].model_fields_set
    assert cleared.task_edits[0].fixed_start_at is None
    with pytest.raises(ValidationError):
        PlanPatchBody.model_validate(
            {**base, "taskEdits": [{**fields, "fixedStartAt": "2026-12-08T09:00:10Z"}]}
        )


def _study_task(
    task_key: str,
    course_id: str,
    point_id: str,
    *,
    deps: list[str] | None = None,
    minutes: int = 45,
) -> StudyTask:
    start = datetime(2026, 12, 10, 9, 0, tzinfo=UTC)
    return StudyTask(
        task_key=task_key,
        course_id=course_id,
        knowledge_point_ids=[point_id],
        title=f"复习-{task_key}",
        kind="review",
        reason="巩固核心考点",
        required=True,
        estimated_minutes=minutes,
        priority=2,
        dependency_task_keys=deps or [],
        source_refs=[],
        start_at=start,
        end_at=start + timedelta(minutes=minutes),
        status="completed",
        remaining_minutes=0,
        progress_revision=2,
        overdue=False,
        execution_state="valid",
        execution_reasons=[],
        fixed_start_at=None,
    )


def _activation_scope(course_id: str, point_ids: list[str]) -> Scope:
    exam_at = datetime(2026, 12, 25, 9, 0, tzinfo=UTC)
    course = SimpleNamespace(id=course_id, exam_at=exam_at, priority=2)
    points = {
        pid: SimpleNamespace(
            id=pid,
            course_id=course_id,
            included=True,
            origin="generated",
            title=f"知识点-{pid[:4]}",
            chapter="第1章",
            description="核心考点",
        )
        for pid in point_ids
    }
    sources = {
        pid: [
            SourceRef(
                chunk_id=f"chunk-{idx}",
                material_id="11111111-1111-4111-8111-111111111111",
                file_name="ch1.pdf",
                page=idx + 1,
                valid=True,
            )
        ]
        for idx, pid in enumerate(point_ids)
    }
    return Scope(courses={course_id: course}, points=points, sources=sources, mastery={})


def test_activate_completed_plan_switches_in_place_preserving_state(monkeypatch):
    uid = "44444444-4444-4444-8444-444444444444"
    cid = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
    p1 = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"
    p2 = "cccccccc-cccc-4ccc-8ccc-cccccccccccc"
    t1 = _study_task("11111111-1111-4111-8111-111111111111", cid, p1, minutes=40)
    t2 = _study_task(
        "22222222-2222-4222-8222-222222222222", cid, p2, deps=[t1.task_key], minutes=50
    )
    now = datetime(2026, 12, 18, 10, 0, tzinfo=UTC)
    v_old = PlanVersionRow(
        id="55555555-5555-4555-8555-555555555555",
        user_id=uid,
        draft_id="66666666-6666-4666-8666-666666666666",
        base_version_id=None,
        version_number=1,
        status="superseded",
        course_ids=[cid],
        confirmed_at=datetime(2026, 12, 10, 8, 0, tzinfo=UTC),
        tasks=[t1.model_dump(mode="json"), t2.model_dump(mode="json")],
        name="旧的已完成计划",
    )
    v_cur = PlanVersionRow(
        id="77777777-7777-4777-8777-777777777777",
        user_id=uid,
        draft_id="88888888-8888-4888-8888-888888888888",
        base_version_id=v_old.id,
        version_number=2,
        status="active",
        course_ids=[cid],
        confirmed_at=datetime(2026, 12, 15, 8, 0, tzinfo=UTC),
        tasks=[],
        name="当前新计划",
    )
    user = SimpleNamespace(id=uid, input_revision=3)
    progress = {
        t1.task_key: SimpleNamespace(
            status="completed",
            remaining_minutes=0,
            revision=2,
            completed_at=datetime(2026, 12, 11, 8, 0, tzinfo=UTC),
            prior_in_progress_minutes=None,
        ),
        t2.task_key: SimpleNamespace(
            status="completed",
            remaining_minutes=0,
            revision=2,
            completed_at=datetime(2026, 12, 12, 8, 0, tzinfo=UTC),
            prior_in_progress_minutes=None,
        ),
    }
    scope = _activation_scope(cid, [p1, p2])
    added: list[object] = []
    db = SimpleNamespace(flush=AsyncMock(), add=added.append)

    plans = PostgresPlans(sessions=None)  # type: ignore[arg-type]

    @asynccontextmanager
    async def fake_account(_token_hash, _write=None):
        yield db, user, now

    monkeypatch.setattr(plans, "_account", fake_account)
    monkeypatch.setattr(plans, "_owned_version", AsyncMock(return_value=v_old))
    monkeypatch.setattr(plans_repo, "_replay", AsyncMock(return_value=None))
    monkeypatch.setattr(
        plans_repo,
        "_save_replay",
        AsyncMock(side_effect=lambda *_a, **_kw: _a[6]),
    )
    monkeypatch.setattr(plans_repo, "active_version", AsyncMock(return_value=v_cur))
    monkeypatch.setattr(plans_repo, "task_progress", AsyncMock(return_value=progress))
    monkeypatch.setattr(plans_repo, "load_scope", AsyncMock(return_value=scope))

    res = asyncio.run(
        plans.activate_version(
            PlanWrite(b"token", "csrf"),
            v_old.id,
            PlanVersionActivateRequest.model_validate({"idempotencyKey": "idem-1"}),
        )
    )

    assert v_cur.status == "superseded"
    assert v_old.status == "active"
    assert user.input_revision == 4
    assert added == []  # No duplicate version, draft, or reset progress created
    assert res.plan.id == v_old.id
    assert res.plan.version_number == 1
    assert res.plan.name == "旧的已完成计划"
    assert res.plan.status == "active"
    assert [t.task_key for t in res.plan.tasks] == [t1.task_key, t2.task_key]
    assert all(t.status == "completed" for t in res.plan.tasks)
    assert all(t.execution_state == "valid" for t in res.plan.tasks)


def test_create_replan_continue_on_all_completed_plan_guides_fresh_mode(monkeypatch):
    uid = "44444444-4444-4444-8444-444444444444"
    cid = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
    p1 = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"
    t1 = _study_task("11111111-1111-4111-8111-111111111111", cid, p1, minutes=40)
    now = datetime(2026, 12, 18, 10, 0, tzinfo=UTC)
    v_cur = PlanVersionRow(
        id="55555555-5555-4555-8555-555555555555",
        user_id=uid,
        draft_id="66666666-6666-4666-8666-666666666666",
        base_version_id=None,
        version_number=1,
        status="active",
        course_ids=[cid],
        confirmed_at=datetime(2026, 12, 10, 8, 0, tzinfo=UTC),
        tasks=[t1.model_dump(mode="json")],
        name="已完成方案",
    )
    user = SimpleNamespace(id=uid, input_revision=2)
    scope = _activation_scope(cid, [p1])
    progress = {
        t1.task_key: SimpleNamespace(
            status="completed",
            remaining_minutes=0,
            revision=2,
            completed_at=datetime(2026, 12, 11, 8, 0, tzinfo=UTC),
            prior_in_progress_minutes=None,
        )
    }
    db = SimpleNamespace(get=AsyncMock(return_value=None))
    plans = PostgresPlans(sessions=None)  # type: ignore[arg-type]

    @asynccontextmanager
    async def fake_account(_token_hash, _write=None):
        yield db, user, now

    monkeypatch.setattr(plans, "_account", fake_account)
    monkeypatch.setattr(plans_repo, "load_scope", AsyncMock(return_value=scope))
    monkeypatch.setattr(plans_repo, "_replay", AsyncMock(return_value=None))
    monkeypatch.setattr(plans_repo, "active_version", AsyncMock(return_value=v_cur))
    monkeypatch.setattr(plans_repo, "task_progress", AsyncMock(return_value=progress))
    monkeypatch.setattr(
        plans_repo,
        "timing",
        AsyncMock(
            return_value=SimpleNamespace(
                timezone="Asia/Shanghai",
                planning_start=now,
                windows=[],
                daily_limits=[],
            )
        ),
    )
    monkeypatch.setattr(plans_repo, "require_plan_consent", AsyncMock(return_value=None))

    from app.application.errors import ContractError
    from app.application.schemas.api.generated import ReplanRequest

    req = ReplanRequest.model_validate(
        {
            "mode": "replan",
            "courseIds": [cid],
            "basePlanVersionId": v_cur.id,
            "consentId": "99999999-9999-4999-8999-999999999999",
            "idempotencyKey": "idem-continue-completed",
            "scopeMode": "continue",
        }
    )
    with pytest.raises(ContractError) as exc:
        asyncio.run(plans.create(PlanWrite(b"token", "csrf"), req))
    assert exc.value.code == "INVALID_STATE"
    assert "新方案" in exc.value.message
