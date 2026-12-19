"""Unit tests for per-plan chat persistence schemas and thread-binding logic."""

import asyncio
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock

from app.application.schemas.api.generated import (
    PlanChatHistoryResponse,
    PlanChatMessageCreateRequest,
)
from app.infrastructure.db.models.plan import PlanChatMessageRow
from app.infrastructure.db.repositories.plans import PostgresPlans


def _msg_row(
    *,
    msg_id: str,
    user_id: str,
    thread_key: str,
    plan_version_id: str | None,
    client_turn_id: str,
    role: str,
    content: str,
    seq: int,
    meta: dict | None = None,
) -> PlanChatMessageRow:
    return PlanChatMessageRow(
        id=msg_id,
        user_id=user_id,
        thread_key=thread_key,
        plan_version_id=plan_version_id,
        client_turn_id=client_turn_id,
        role=role,
        content=content,
        meta=meta or {},
        seq=seq,
        created_at=datetime(2026, 12, 18, 9, 0, seq, tzinfo=UTC),
    )


def test_chat_message_dto_roundtrip_and_thread_keys():
    assert PostgresPlans._chat_thread_key(None) == "workspace"
    vid = "11111111-1111-4111-8111-111111111111"
    assert PostgresPlans._chat_thread_key(vid) == f"version:{vid}"

    req = PlanChatMessageCreateRequest.model_validate(
        {
            "planVersionId": vid,
            "clientTurnId": "ai-1",
            "role": "assistant",
            "content": "已生成草案",
            "status": "done",
            "intent": "plan",
            "routedBy": "llm",
            "elapsedSeconds": 5,
            "thinkingSteps": ["先攻薄弱点"],
            "stageHistory": [
                {
                    "stage": "route_intent",
                    "title": "意图识别",
                    "detail": "排程需求",
                    "done": True,
                }
            ],
            "sources": [
                {
                    "materialId": "22222222-2222-4222-8222-222222222222",
                    "fileName": "slides.pdf",
                    "page": 3,
                }
            ],
        }
    )
    meta = req.model_dump(
        mode="json",
        by_alias=True,
        exclude={"plan_version_id", "client_turn_id", "role", "content"},
    )
    row = _msg_row(
        msg_id="33333333-3333-4333-8333-333333333333",
        user_id="44444444-4444-4444-8444-444444444444",
        thread_key=f"version:{vid}",
        plan_version_id=vid,
        client_turn_id=req.client_turn_id,
        role=req.role,
        content=req.content,
        seq=1,
        meta=meta,
    )
    dto = PostgresPlans._chat_message_dto(row)
    assert dto.client_turn_id == "ai-1"
    assert dto.plan_version_id == vid
    assert dto.elapsed_seconds == 5.0
    assert dto.thinking_steps == ["先攻薄弱点"]
    assert dto.sources[0].page == 3

    history = PlanChatHistoryResponse(plan_version_id=vid, items=[dto], total=1)
    assert history.total == 1


def test_confirm_rebinds_workspace_messages_to_new_version():
    uid = "u-1"
    v_new = SimpleNamespace(id="v-new")
    draft = SimpleNamespace(id="d-1", mode="initial")
    ws_rows = [
        _msg_row(
            msg_id="m-1",
            user_id=uid,
            thread_key="workspace",
            plan_version_id=None,
            client_turn_id="u-1",
            role="user",
            content="帮我安排复习",
            seq=1,
        ),
        _msg_row(
            msg_id="m-2",
            user_id=uid,
            thread_key="workspace",
            plan_version_id=None,
            client_turn_id="a-1",
            role="assistant",
            content="已生成草案",
            seq=2,
            meta={"draftId": "d-1"},
        ),
    ]
    db = SimpleNamespace(
        scalars=AsyncMock(return_value=SimpleNamespace(all=lambda: ws_rows)),
        add=lambda _obj: None,
    )
    plans = PostgresPlans(sessions=None)  # type: ignore[arg-type]
    asyncio.run(
        plans._bind_chat_history_on_confirm(
            db,
            uid,
            None,
            draft,
            v_new,
            is_fresh_plan=False,  # type: ignore[arg-type]
        )
    )
    assert all(r.thread_key == "version:v-new" for r in ws_rows)
    assert all(r.plan_version_id == "v-new" for r in ws_rows)
    assert [r.seq for r in ws_rows] == [1, 2]


def test_confirm_continue_replan_clones_prior_and_moves_draft_exchange():
    uid = "u-1"
    v_old = SimpleNamespace(id="v-old")
    v_new = SimpleNamespace(id="v-new")
    draft = SimpleNamespace(id="d-2", mode="replan")
    old_rows = [
        _msg_row(
            msg_id="m-1",
            user_id=uid,
            thread_key="version:v-old",
            plan_version_id="v-old",
            client_turn_id="u-1",
            role="user",
            content="旧问题",
            seq=1,
        ),
        _msg_row(
            msg_id="m-2",
            user_id=uid,
            thread_key="version:v-old",
            plan_version_id="v-old",
            client_turn_id="a-1",
            role="assistant",
            content="旧回答",
            seq=2,
        ),
        _msg_row(
            msg_id="m-3",
            user_id=uid,
            thread_key="version:v-old",
            plan_version_id="v-old",
            client_turn_id="u-2",
            role="user",
            content="周末多练题",
            seq=3,
            meta={"scopeMode": "continue"},
        ),
        _msg_row(
            msg_id="m-4",
            user_id=uid,
            thread_key="version:v-old",
            plan_version_id="v-old",
            client_turn_id="a-2",
            role="assistant",
            content="已重排",
            seq=4,
            meta={"draftId": "d-2"},
        ),
    ]
    added: list[PlanChatMessageRow] = []
    calls = iter([[], old_rows])
    db = SimpleNamespace(
        scalars=AsyncMock(side_effect=lambda *_a, **_kw: SimpleNamespace(all=lambda: next(calls))),
        add=added.append,
    )
    plans = PostgresPlans(sessions=None)  # type: ignore[arg-type]
    asyncio.run(
        plans._bind_chat_history_on_confirm(
            db,
            uid,
            v_old,
            draft,
            v_new,
            is_fresh_plan=False,  # type: ignore[arg-type]
        )
    )
    # Earlier turns stay on v-old and are cloned into v-new
    assert old_rows[0].thread_key == "version:v-old"
    assert old_rows[1].thread_key == "version:v-old"
    assert len(added) == 2
    assert all(r.thread_key == "version:v-new" for r in added)
    assert [r.seq for r in added] == [1, 2]
    # Replan exchange moves to v-new right after the cloned context
    assert old_rows[2].thread_key == "version:v-new"
    assert old_rows[3].thread_key == "version:v-new"
    assert [old_rows[2].seq, old_rows[3].seq] == [3, 4]


def test_confirm_fresh_replan_moves_only_new_exchange_without_cloning_old():
    uid = "u-1"
    v_old = SimpleNamespace(id="v-old")
    v_new = SimpleNamespace(id="v-new")
    draft = SimpleNamespace(id="d-3", mode="replan")
    old_rows = [
        _msg_row(
            msg_id="m-1",
            user_id=uid,
            thread_key="version:v-old",
            plan_version_id="v-old",
            client_turn_id="u-1",
            role="user",
            content="旧方案内容",
            seq=1,
        ),
        _msg_row(
            msg_id="m-2",
            user_id=uid,
            thread_key="version:v-old",
            plan_version_id="v-old",
            client_turn_id="u-2",
            role="user",
            content="新建只复习计网的独立方案",
            seq=2,
            meta={"scopeMode": "fresh"},
        ),
        _msg_row(
            msg_id="m-3",
            user_id=uid,
            thread_key="version:v-old",
            plan_version_id="v-old",
            client_turn_id="a-2",
            role="assistant",
            content="已生成独立草案",
            seq=3,
            meta={"draftId": "d-3"},
        ),
    ]
    added: list[PlanChatMessageRow] = []
    calls = iter([[], old_rows])
    db = SimpleNamespace(
        scalars=AsyncMock(side_effect=lambda *_a, **_kw: SimpleNamespace(all=lambda: next(calls))),
        add=added.append,
    )
    plans = PostgresPlans(sessions=None)  # type: ignore[arg-type]
    asyncio.run(
        plans._bind_chat_history_on_confirm(
            db,
            uid,
            v_old,
            draft,
            v_new,
            is_fresh_plan=True,  # type: ignore[arg-type]
        )
    )
    assert added == []
    assert old_rows[0].thread_key == "version:v-old"
    assert old_rows[1].thread_key == "version:v-new"
    assert old_rows[2].thread_key == "version:v-new"
    assert [old_rows[1].seq, old_rows[2].seq] == [1, 2]


def test_confirm_ignores_abandoned_workspace_messages_when_draft_came_from_current():
    uid = "u-1"
    v_old = SimpleNamespace(id="v-old")
    v_new = SimpleNamespace(id="v-new")
    draft = SimpleNamespace(id="d-9", mode="replan")
    abandoned_ws = [
        _msg_row(
            msg_id="ws-1",
            user_id=uid,
            thread_key="workspace",
            plan_version_id=None,
            client_turn_id="u-ws",
            role="user",
            content="之前随手打开的新建方案",
            seq=1,
        )
    ]
    current_rows = [
        _msg_row(
            msg_id="m-1",
            user_id=uid,
            thread_key="version:v-old",
            plan_version_id="v-old",
            client_turn_id="u-1",
            role="user",
            content="调整软工排程",
            seq=1,
            meta={"scopeMode": "continue"},
        ),
        _msg_row(
            msg_id="m-2",
            user_id=uid,
            thread_key="version:v-old",
            plan_version_id="v-old",
            client_turn_id="a-1",
            role="assistant",
            content="已生成草案",
            seq=2,
            meta={"draftId": "d-9"},
        ),
    ]
    calls = iter([abandoned_ws, current_rows])
    db = SimpleNamespace(
        scalars=AsyncMock(side_effect=lambda *_a, **_kw: SimpleNamespace(all=lambda: next(calls))),
        add=lambda _obj: None,
    )
    plans = PostgresPlans(sessions=None)  # type: ignore[arg-type]
    asyncio.run(
        plans._bind_chat_history_on_confirm(
            db,
            uid,
            v_old,
            draft,
            v_new,
            is_fresh_plan=False,  # type: ignore[arg-type]
        )
    )
    # Abandoned workspace stays untouched; real draft exchange moves cleanly to v-new
    assert abandoned_ws[0].thread_key == "workspace"
    assert current_rows[0].thread_key == "version:v-new"
    assert current_rows[1].thread_key == "version:v-new"
