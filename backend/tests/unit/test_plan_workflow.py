import asyncio
import json
import re
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from backend.tests.fakes.workflow_ports import (
    FakeCheckpointStore,
    FakeWorkflowPorts,
    SequenceModel,
    job_context,
    model_response,
)

from app.application.agents.common import JobBoundModelPort
from app.application.agents.planning import generate_plan
from app.application.agents.planning.batches import initial_plan_batches, should_batch_initial_plan
from app.application.errors import ContractError
from app.application.schemas.agent import PlanningInput, PlanningOutput
from app.application.schemas.agent.common import Dependency
from app.application.schemas.internal import (
    InitialPlanWorkflowRequest,
    PlanDraftResult,
    ReplanWorkflowRequest,
    WorkflowFailed,
    WorkflowSucceeded,
)
from app.application.workflows.common import WorkflowContext
from app.application.workflows.dispatcher import run_workflow
from app.application.workflows.plan_capacity import has_verified_capacity_gap
from app.application.workflows.plan_generation import _generate_in_batches, _incremental_replan
from app.domain.scheduling.schemas import (
    BusyWindow,
    DayLimit,
    Placement,
    ScheduleCourse,
    ScheduleInput,
    ScheduleResult,
    ScheduleTask,
    TimeWindow,
    UnscheduledTask,
    UsedDay,
    ValidationResult,
    Violation,
)


@pytest.fixture(scope="module")
def planning_examples():
    path = Path(__file__).resolve().parents[3] / "docs/development/interface-contracts.md"
    text = path.read_text(encoding="utf-8")
    section = text.split("### 6.4 Planning Agent", 1)[1].split("### 6.5", 1)[0]
    blocks = re.findall(r"```json\s*\n(.*?)```", section, re.DOTALL)
    return tuple(
        model.model_validate_json(payload)
        for model, payload in zip((PlanningInput, PlanningOutput) * 2, blocks, strict=True)
    )


class ReplanData:
    def __init__(self, base, snapshot):
        self.base = base
        self.load_replanning_snapshot = AsyncMock(return_value=snapshot)

    def __getattr__(self, name):
        return getattr(self.base, name)


def planning_setup(examples, *, mode="initial", with_loader=True):
    snapshot, output = examples[:2] if mode == "initial" else examples[2:]
    course_ids = [course.course_id for course in snapshot.courses]
    ctx = job_context(
        "plan_generation" if mode == "initial" else "replan",
        allowed_course_ids=course_ids,
        input_revision=snapshot.input_revision,
    )
    if mode == "initial":
        request = InitialPlanWorkflowRequest(
            kind="plan_generation", course_ids=course_ids, base_plan_version_id=None, mode="initial"
        )
    else:
        request = ReplanWorkflowRequest(
            kind="replan",
            course_ids=course_ids,
            base_plan_version_id=snapshot.base_plan_version_id,
            mode="replan",
        )
    ports = FakeWorkflowPorts()
    ports.data.load_planning_input.return_value = snapshot
    if mode == "replan" and with_loader:
        from app.application.workflows.capabilities import ReplanningSnapshot

        ports.data = ReplanData(ports.data, ReplanningSnapshot(snapshot, frozenset()))
    ports.model = SequenceModel([model_response(output)])
    ports.data.normalize_plan.return_value = ScheduleInput(
        schema_version="1.0",
        timezone=snapshot.timezone,
        now_at=snapshot.now_at,
        planning_start_at=snapshot.planning_start_at,
        courses=[
            ScheduleCourse(
                course_id=course.course_id, exam_at=course.exam_at, priority=course.priority
            )
            for course in snapshot.courses
        ],
        availability=snapshot.availability,
        daily_limits=snapshot.daily_limits,
        tasks=[
            ScheduleTask(
                task_key=item.existing_task_key or f"new_task_{index}",
                course_id=item.course_id,
                knowledge_point_ids=item.knowledge_point_ids,
                title=item.title,
                kind=item.kind,
                reason=item.reason,
                required=item.required,
                estimated_minutes=item.estimated_minutes,
                priority=item.priority,
                mastery_score=None,
                dependency_task_keys=[],
                fixed_start_at=None,
                blocked_reason=None,
            )
            for index, item in enumerate(output.tasks)
        ],
        completed_tasks=snapshot.completed_tasks,
        fixed_busy_windows=[],
        fixed_daily_used=[],
    )
    ports.publication.save_plan_draft.return_value = PlanDraftResult(
        type="plan_draft", draft_id="draft_01", revision=1
    )
    return ctx, request, ports, snapshot, output


def scheduler_result(ports, *, feasibility="feasible", false_claim=False):
    schedule = ports.data.normalize_plan.return_value
    tasks = schedule.tasks
    start = schedule.planning_start_at
    omitted = []
    if feasibility == "not_found":
        schedule = schedule.model_copy(
            update={
                "availability": [
                    TimeWindow(start_at=start, end_at=start + timedelta(minutes=40)),
                    TimeWindow(
                        start_at=start + timedelta(minutes=60),
                        end_at=start + timedelta(minutes=100),
                    ),
                ],
                "daily_limits": [DayLimit(date=start.date(), max_minutes=80)],
            }
        )
        omitted = tasks[:1]
    elif feasibility == "proven_insufficient" or false_claim:
        schedule = schedule.model_copy(
            update={
                "availability": [TimeWindow(start_at=start, end_at=start + timedelta(minutes=60))],
                "daily_limits": [DayLimit(date=start.date(), max_minutes=60)],
            }
        )
        omitted = tasks[1:]
    ports.data.normalize_plan.return_value = schedule
    capacity = {"availability": schedule.availability, "daily_limits": schedule.daily_limits}
    if isinstance(ports.data, ReplanData):
        loaded = ports.data.load_replanning_snapshot.return_value
        ports.data.load_replanning_snapshot.return_value = type(loaded)(
            loaded.snapshot.model_copy(update=capacity), loaded.allowed_new_knowledge_point_ids
        )
    else:
        loaded = ports.data.load_planning_input.return_value
        ports.data.load_planning_input.return_value = loaded.model_copy(update=capacity)

    placements = []
    for task in tasks:
        if task in omitted:
            continue
        end = start + timedelta(minutes=task.estimated_minutes)
        placements.append(Placement(task_key=task.task_key, start_at=start, end_at=end))
        start = end
    missing = [task.task_key for task in omitted if task.required]
    violations = (
        [Violation(code="MISSING_REQUIRED_TASK", task_keys=missing, date=None, details={})]
        if missing
        else []
    )
    ports.scheduler.schedule_tasks.return_value = ScheduleResult(
        schema_version="1.0",
        scheduled_tasks=placements,
        unscheduled_tasks=[
            UnscheduledTask(
                task_key=task.task_key,
                reason_code=task.blocked_reason or "NO_CONTIGUOUS_SLOT",
                reason="未找到连续学习时段。",
                blocking_task_keys=[],
            )
            for task in omitted
        ],
        violations=[] if false_claim else violations,
        feasibility=feasibility,
        gap_minutes=15 if feasibility == "proven_insufficient" else None,
    )
    ports.scheduler.validate_schedule.return_value = ValidationResult(
        valid=not violations, violations=violations
    )


def test_two_course_initial_plan_runs_scheduler_and_saves_only_a_draft(planning_examples):
    ctx, request, ports, snapshot, output = planning_setup(planning_examples)
    scheduler_result(ports)

    result = asyncio.run(run_workflow(ctx, request, ports))

    assert isinstance(result, WorkflowSucceeded)
    assert result.result == PlanDraftResult(type="plan_draft", draft_id="draft_01", revision=1)
    ports.data.load_planning_input.assert_awaited_once_with(
        ctx, request.course_ids, None, "initial"
    )
    ports.data.normalize_plan.assert_awaited_once_with(ctx, snapshot, output)
    schedule = ports.data.normalize_plan.return_value
    scheduled = ports.scheduler.schedule_tasks.return_value.scheduled_tasks
    ports.scheduler.validate_schedule.assert_called_once_with(schedule, scheduled)
    ports.publication.save_plan_draft.assert_awaited_once()


def _initial_plan_with_points(planning_examples, count):
    ctx, _, ports, snapshot, template = planning_setup(planning_examples)
    course = snapshot.courses[0]
    seed = course.knowledge_points[0]
    point_ids = [f"course_point_{i:03}" for i in range(count)]
    points = [
        seed.model_copy(update={"knowledge_point_id": key, "description": "课程内容 " * 230})
        for key in point_ids
    ]
    snapshot = snapshot.model_copy(
        update={
            "courses": [course.model_copy(update={"knowledge_points": points})],
            "mastery": [
                snapshot.mastery[0].model_copy(update={"knowledge_point_id": key})
                for key in point_ids
            ],
            "required_knowledge_point_ids": point_ids,
        }
    )
    batches = list(initial_plan_batches(snapshot))

    outputs = []
    for batch in batches:
        aliases = list(batch.point_ids)
        tasks = [
            template.tasks[0].model_copy(
                update={
                    "local_key": f"task_{i}",
                    "course_id": course.course_id,
                    "knowledge_point_ids": aliases[i : i + 10],
                    "dependency_keys": [f"task_{i - 10}"] if i else [],
                }
            )
            for i in range(0, len(aliases), 10)
        ]
        outputs.append(PlanningOutput(schema_version="1.0", tasks=tasks, adjustment_reason=None))
    return ctx, ports, snapshot, batches, outputs


@pytest.fixture
def large_initial_plan(planning_examples):
    return _initial_plan_with_points(planning_examples, 277)


@pytest.mark.parametrize("count, sizes", [(20, [20]), (21, [20, 1]), (49, [20, 20, 9])])
def test_initial_plan_batch_boundary(planning_examples, count, sizes):
    _, _, snapshot, batches, _ = _initial_plan_with_points(planning_examples, count)
    assert should_batch_initial_plan(snapshot) == (len(sizes) > 1)
    assert [len(batch.point_ids) for batch in batches] == sizes


def test_large_initial_plan_batches_repair_coverage_and_restore_checkpoints(large_initial_plan):
    ctx, ports, snapshot, batches, outputs = large_initial_plan
    assert [len(batch.point_ids) for batch in batches] == [20] * 13 + [17]
    point_ids = snapshot.required_knowledge_point_ids
    incomplete = outputs[0].model_copy(update={"tasks": outputs[0].tasks[:1]})
    ports.checkpoints = FakeCheckpointStore()
    ports.model = SequenceModel([model_response(output) for output in [incomplete, *outputs]])
    run = WorkflowContext(ctx, ports)

    merged = asyncio.run(_generate_in_batches(run, snapshot))
    assert len(ports.model.calls) == len(batches) + 1
    repair_request = ports.model.calls[1][1]
    assert "遗漏" in repair_request.messages[-1].content
    for _, request in ports.model.calls:
        compact = json.loads(request.messages[1].content)
        assert request.timeout_seconds == 60
        assert len(compact["required_knowledge_point_ids"]) <= 20
        assert all(key.startswith("p") for key in compact["required_knowledge_point_ids"])
        assert max(len(p["description"]) for p in compact["courses"][0]["knowledge_points"]) <= 240

    covered = [key for task in merged.tasks for key in task.knowledge_point_ids]
    assert sorted(covered) == sorted(point_ids)
    assert len({task.local_key for task in merged.tasks}) == len(merged.tasks)
    assert merged.tasks[1].dependency_keys == [merged.tasks[0].local_key]
    assert merged.tasks[5].dependency_keys == [merged.tasks[4].local_key]

    restored = asyncio.run(_generate_in_batches(run, snapshot))
    assert restored == merged
    assert len(ports.model.calls) == len(batches) + 1


def test_rebuild_invalid_batches_from_original_chapters(large_initial_plan):
    ctx, ports, snapshot, batches, outputs = large_initial_plan
    point_ids = snapshot.required_knowledge_point_ids
    course = snapshot.courses[0]
    run = WorkflowContext(ctx, ports)
    # Reproduce a repeated out-of-range reference on the second batch. The first
    # batch repeats every point, and the last batch references another course.
    duplicated = outputs[0].model_copy(
        update={
            "tasks": [
                *outputs[0].tasks,
                *[
                    task.model_copy(update={"local_key": f"again_{i}"})
                    for i, task in enumerate(outputs[0].tasks)
                ],
            ]
        }
    )
    unknown = outputs[1].model_copy(deep=True)
    unknown.tasks[0].knowledge_point_ids[0] = "p21"
    foreign = outputs[-1].model_copy(deep=True)
    foreign.tasks[0] = foreign.tasks[0].model_copy(update={"course_id": "foreign"})
    attempts = [duplicated] * 2 + [unknown] * 2 + outputs[2:-1] + [foreign] * 2
    ports.checkpoints = FakeCheckpointStore()
    ports.model = SequenceModel([model_response(item) for item in attempts])
    rebuilt = asyncio.run(_generate_in_batches(run, snapshot))
    assert sorted(key for t in rebuilt.tasks for key in t.knowledge_point_ids) == sorted(point_ids)
    assert all(t.course_id == course.course_id for t in rebuilt.tasks)
    for i in (0, 1, -1):
        group = json.loads(ports.model.calls[i * 2][1].messages[1].content)["chapter_groups"]
        assert [p for section in group for p in section] == list(batches[i].point_ids)
    local = [task for task in rebuilt.tasks if task.reason.startswith("系统按章节")]
    assert sum(len(t.knowledge_point_ids) for t in local) == 57
    assert all(t.required and t.kind == "review" and not t.dependency_keys for t in local)
    assert all(t.estimated_minutes == snapshot.preferred_task_minutes for t in local)
    assert asyncio.run(_generate_in_batches(run, snapshot)) == rebuilt


@pytest.mark.parametrize(
    "code", ["MODEL_CONSENT_REVOKED", "MODEL_TIMEOUT", "BUDGET_EXCEEDED", "MODEL_OUTPUT_INVALID"]
)
def test_batch_repair_never_hides_model_call_errors(planning_examples, code):
    ctx, _, ports, snapshot, template = planning_setup(planning_examples)
    batch = next(initial_plan_batches(snapshot))
    bad = template.model_copy(update={"tasks": []})
    ports.model = SequenceModel([model_response(bad), ContractError(code, "stopped")])

    with pytest.raises(ContractError) as caught:
        asyncio.run(
            generate_plan(
                batch.snapshot, ports.tools, JobBoundModelPort(ctx, ports.model), repair_batch=True
            )
        )
    assert caught.value.code == code


@pytest.mark.parametrize("scenario", ["recall", "model", "truncated"])
def test_incremental_replan_keeps_old_work_out_of_the_model(planning_examples, scenario):
    recall = scenario == "recall"
    ctx, _, ports, snapshot, output = planning_setup(planning_examples, mode="replan")
    course = snapshot.courses[0]
    point = course.knowledge_points[0].model_copy(
        update={
            "knowledge_point_id": "new_point",
            "title": "Stream",
            "source_chunk_ids": ["source"],
        }
    )
    mastery = snapshot.mastery[0].model_copy(update={"knowledge_point_id": "new_point"})
    instruction = "根据最新测验，为「Stream」补充一次间隔巩固，保留已完成进度和未完成任务。"
    snapshot = snapshot.model_copy(
        update={
            "courses": [
                course.model_copy(update={"knowledge_points": [*course.knowledge_points, point]}),
                *snapshot.courses[1:],
            ],
            "mastery": [*snapshot.mastery, mastery],
            "required_knowledge_point_ids": [*snapshot.required_knowledge_point_ids, "new_point"],
            "user_instruction": instruction if recall else "补充新内容",
        }
    )
    added = output.tasks[0].model_copy(
        update={
            "existing_task_key": None,
            "local_key": "rp_1",
            "knowledge_point_ids": ["p1"],
            "dependency_keys": [],
            "estimated_minutes": 15,
            "course_id": course.course_id,
        }
    )
    if scenario == "truncated":
        ports.model = SequenceModel(
            [
                ContractError(
                    "MODEL_OUTPUT_INVALID", "length", True, details={"reason": "planning_truncated"}
                )
            ]
        )
    else:
        ports.model = SequenceModel([model_response(output.model_copy(update={"tasks": [added]}))])
    ports.checkpoints = FakeCheckpointStore()
    result = asyncio.run(
        _incremental_replan(WorkflowContext(ctx, ports), snapshot, frozenset({"new_point"}))
    )
    old, new = result.tasks
    assert old.existing_task_key == snapshot.remaining_tasks[0].task_key
    assert old.estimated_minutes == snapshot.remaining_tasks[0].remaining_minutes
    assert new.knowledge_point_ids == ["new_point"] and new.existing_task_key is None
    if scenario == "truncated":
        assert new.kind == "review" and new.estimated_minutes == snapshot.preferred_task_minutes
    if recall:
        assert not ports.model.calls
    else:
        assert len(ports.model.calls) == 1
        payload = json.loads(ports.model.calls[0][1].messages[1].content)
        assert payload["remaining_tasks"] == payload["completed_tasks"] == []
        assert payload["allowed_new_knowledge_point_ids"] == ["p1"]
        assert len(payload["courses"][0]["knowledge_points"]) == 1


def test_replan_uses_snapshot_and_explicit_empty_new_scope_from_same_revision(planning_examples):
    ctx, request, ports, snapshot, output = planning_setup(planning_examples, mode="replan")
    scheduler_result(ports)
    result = asyncio.run(run_workflow(ctx, request, ports))

    assert isinstance(result, WorkflowSucceeded)
    ports.data.load_planning_input.assert_not_awaited()
    ports.data.load_replanning_snapshot.assert_awaited_once_with(
        ctx, request.course_ids, request.base_plan_version_id
    )
    assert not ports.model.calls
    _, original, merged = ports.data.normalize_plan.await_args.args
    assert original == snapshot
    assert merged.tasks[0].existing_task_key == snapshot.remaining_tasks[0].task_key
    assert merged.tasks[0].title == snapshot.remaining_tasks[0].title
    schedule = ports.scheduler.schedule_tasks.call_args.args[0]
    assert [task.task_key for task in schedule.tasks] == ["task_01"]
    assert schedule.tasks[0].estimated_minutes == 20
    assert schedule.completed_tasks == snapshot.completed_tasks


@pytest.mark.parametrize("problem", ["missing_loader", "missing_scope", "wrong_revision"])
def test_replan_missing_authoritative_handoff_stops_before_model(planning_examples, problem):
    ctx, request, ports, snapshot, _ = planning_setup(
        planning_examples, mode="replan", with_loader=problem != "missing_loader"
    )
    if problem != "missing_loader":
        from app.application.workflows.capabilities import ReplanningSnapshot

        if problem == "missing_scope":
            ports.data.load_replanning_snapshot.return_value = ReplanningSnapshot(snapshot, None)
        else:
            snapshot = snapshot.model_copy(update={"input_revision": snapshot.input_revision + 1})
            ports.data.load_replanning_snapshot.return_value = ReplanningSnapshot(
                snapshot, frozenset()
            )
    result = asyncio.run(run_workflow(ctx, request, ports))

    assert isinstance(result, WorkflowFailed)
    assert result.error.stage == "load_snapshot"
    assert result.error.code == (
        "INPUT_CHANGED" if problem == "wrong_revision" else "INTERNAL_ERROR"
    )
    assert not ports.model.calls
    ports.data.load_planning_input.assert_not_awaited()
    ports.publication.save_plan_draft.assert_not_awaited()


@pytest.mark.parametrize(("feasibility", "gap"), [("not_found", None), ("proven_insufficient", 15)])
def test_two_infeasibility_kinds_save_an_unconfirmable_draft(planning_examples, feasibility, gap):
    ctx, request, ports, _, _ = planning_setup(planning_examples)
    scheduler_result(ports, feasibility=feasibility)

    result = asyncio.run(run_workflow(ctx, request, ports))

    assert isinstance(result, WorkflowSucceeded)
    saved = ports.publication.save_plan_draft.await_args.args[2]
    assert saved.feasibility == feasibility
    assert saved.gap_minutes == gap
    assert len(saved.unscheduled_tasks) == 1


def test_feasible_claim_that_omits_required_work_cannot_save(planning_examples):
    ctx, request, ports, _, _ = planning_setup(planning_examples)
    scheduler_result(ports, false_claim=True)
    result = asyncio.run(run_workflow(ctx, request, ports))

    assert isinstance(result, WorkflowFailed)
    assert (result.error.stage, result.error.code) == ("schedule", "INTERNAL_ERROR")
    ports.scheduler.validate_schedule.assert_called_once()
    ports.publication.save_plan_draft.assert_not_awaited()


def test_proven_insufficient_without_positive_gap_is_rejected(planning_examples):
    ctx, request, ports, _, _ = planning_setup(planning_examples)
    scheduler_result(ports, feasibility="proven_insufficient")
    schedule_result = ports.scheduler.schedule_tasks.return_value
    ports.scheduler.schedule_tasks.return_value = schedule_result.model_copy(
        update={"gap_minutes": None}
    )

    result = asyncio.run(run_workflow(ctx, request, ports))

    assert isinstance(result, WorkflowFailed)
    assert (result.error.stage, result.error.code) == ("schedule", "INTERNAL_ERROR")
    ports.publication.save_plan_draft.assert_not_awaited()


def test_replan_keeps_required_old_task_with_lost_source_as_blocked(planning_examples):
    ctx, request, ports, snapshot, _ = planning_setup(planning_examples, mode="replan")
    loaded = ports.data.load_replanning_snapshot.return_value
    course = snapshot.courses[0]
    point = course.knowledge_points[0].model_copy(update={"source_chunk_ids": []})
    lost_source = snapshot.model_copy(
        update={
            "courses": [
                course.model_copy(update={"knowledge_points": [point]}),
                *snapshot.courses[1:],
            ]
        }
    )
    ports.data.load_replanning_snapshot.return_value = type(loaded)(lost_source, frozenset())
    schedule = ports.data.normalize_plan.return_value
    (original,) = schedule.tasks
    blocked = original.model_copy(update={"blocked_reason": "SOURCE_UNAVAILABLE"})
    ports.data.normalize_plan.return_value = schedule.model_copy(update={"tasks": [blocked]})
    scheduler_result(ports, feasibility="not_found")
    result = asyncio.run(run_workflow(ctx, request, ports))

    assert isinstance(result, WorkflowSucceeded)
    _, saved_input, saved_result, _ = ports.publication.save_plan_draft.await_args.args
    assert saved_input.tasks[0].task_key == "task_01"
    assert saved_input.tasks[0].estimated_minutes == 20
    assert saved_input.tasks[0].blocked_reason == "SOURCE_UNAVAILABLE"
    assert saved_result.scheduled_tasks == []
    assert saved_result.unscheduled_tasks[0].reason_code == "SOURCE_UNAVAILABLE"


@pytest.mark.parametrize("coverage_preserved", [False, True])
def test_normalization_cannot_replace_a_new_task_with_duplicate(
    planning_examples, coverage_preserved
):
    ctx, request, ports, _, output = planning_setup(planning_examples)
    normalized = ports.data.normalize_plan.return_value
    first, second = normalized.tasks
    if coverage_preserved:
        distinct = output.tasks[0].model_copy(
            update={"local_key": "extra", "title": "复习调度机制"}
        )
        ports.model = SequenceModel(
            [model_response(output.model_copy(update={"tasks": [*output.tasks, distinct]}))]
        )
        tasks = [first, second, first.model_copy(update={"task_key": "extra_stable"})]
    else:
        tasks = [first, first.model_copy(update={"task_key": second.task_key})]
    ports.data.normalize_plan.return_value = normalized.model_copy(update={"tasks": tasks})
    scheduler_result(ports)

    result = asyncio.run(run_workflow(ctx, request, ports))

    assert isinstance(result, WorkflowFailed)
    assert (result.error.stage, result.error.code) == ("validate_tasks", "INTERNAL_ERROR")
    ports.scheduler.schedule_tasks.assert_not_called()
    ports.publication.save_plan_draft.assert_not_awaited()


def test_normalization_may_assign_distinct_new_keys_and_reorder_tasks(planning_examples):
    ctx, request, ports, _, _ = planning_setup(planning_examples)
    normalized = ports.data.normalize_plan.return_value
    first, second = normalized.tasks
    ports.data.normalize_plan.return_value = normalized.model_copy(
        update={
            "tasks": [
                second.model_copy(update={"task_key": "backend_second"}),
                first.model_copy(update={"task_key": "backend_first"}),
            ]
        }
    )
    scheduler_result(ports)

    assert isinstance(asyncio.run(run_workflow(ctx, request, ports)), WorkflowSucceeded)
    saved = ports.publication.save_plan_draft.await_args.args[1]
    assert [task.task_key for task in saved.tasks] == ["backend_second", "backend_first"]


@pytest.mark.parametrize("edge_source", ["confirmed_dependencies", "remaining_task"])
@pytest.mark.parametrize("kept", [True, False])
def test_normalization_preserves_confirmed_completed_predecessor(
    planning_examples, edge_source, kept
):
    ctx, request, ports, snapshot, output = planning_setup(planning_examples, mode="replan")
    old = snapshot.remaining_tasks[0]
    predecessor = snapshot.completed_tasks[0].task_key
    changes = (
        {
            "confirmed_dependencies": [
                Dependency(predecessor_key=predecessor, successor_key=old.task_key)
            ]
        }
        if edge_source == "confirmed_dependencies"
        else {"remaining_tasks": [old.model_copy(update={"dependency_task_keys": [predecessor]})]}
    )
    loaded = ports.data.load_replanning_snapshot.return_value
    ports.data.load_replanning_snapshot.return_value = type(loaded)(
        snapshot.model_copy(update=changes), loaded.allowed_new_knowledge_point_ids
    )
    candidate = output.tasks[0].model_copy(update={"dependency_keys": [predecessor]})
    ports.model = SequenceModel([model_response(output.model_copy(update={"tasks": [candidate]}))])
    normalized = ports.data.normalize_plan.return_value
    if kept:
        task = normalized.tasks[0].model_copy(update={"dependency_task_keys": [predecessor]})
        ports.data.normalize_plan.return_value = normalized.model_copy(update={"tasks": [task]})
    scheduler_result(ports)

    result = asyncio.run(run_workflow(ctx, request, ports))

    if kept:
        assert isinstance(result, WorkflowSucceeded)
    else:
        assert isinstance(result, WorkflowFailed)
        assert result.error.stage == "validate_tasks"
        ports.scheduler.schedule_tasks.assert_not_called()
        ports.publication.save_plan_draft.assert_not_awaited()


@pytest.mark.parametrize("field", ["exams", "timezone", "now", "start", "availability", "limits"])
def test_normalization_rejects_mutation_of_authoritative_capacity_inputs(planning_examples, field):
    ctx, request, ports, _, _ = planning_setup(planning_examples)
    scheduler_result(ports, feasibility="proven_insufficient")
    original = ports.data.normalize_plan.return_value
    window = original.availability[0]
    course, other = original.courses
    updates = {
        "exams": {
            "courses": [
                course.model_copy(update={"exam_at": course.exam_at - timedelta(days=1)}),
                other,
            ]
        },
        "timezone": {"timezone": "UTC"},
        "now": {"now_at": original.now_at + timedelta(seconds=1)},
        "start": {"planning_start_at": original.planning_start_at + timedelta(minutes=1)},
        "availability": {
            "availability": [
                window.model_copy(update={"end_at": window.end_at - timedelta(minutes=1)})
            ]
        },
        "limits": {
            "daily_limits": [original.daily_limits[0].model_copy(update={"max_minutes": 59})]
        },
    }
    ports.data.normalize_plan.return_value = original.model_copy(update=updates[field])

    result = asyncio.run(run_workflow(ctx, request, ports))

    assert isinstance(result, WorkflowFailed)
    assert (result.error.stage, result.error.code) == ("validate_tasks", "INTERNAL_ERROR")
    ports.scheduler.schedule_tasks.assert_not_called()
    ports.publication.save_plan_draft.assert_not_awaited()


@pytest.mark.parametrize("claimed_gap", [15, 14])
def test_proven_claim_without_matching_capacity_gap_falls_back_to_not_found(
    planning_examples, claimed_gap
):
    ctx, request, ports, _, _ = planning_setup(planning_examples)
    scheduler_result(ports, feasibility="not_found" if claimed_gap == 15 else "proven_insufficient")
    actual = ports.scheduler.schedule_tasks.return_value
    ports.scheduler.schedule_tasks.return_value = actual.model_copy(
        update={"feasibility": "proven_insufficient", "gap_minutes": claimed_gap}
    )

    result = asyncio.run(run_workflow(ctx, request, ports))

    assert isinstance(result, WorkflowSucceeded)
    saved = ports.publication.save_plan_draft.await_args.args[2]
    assert saved.feasibility == "not_found"
    assert saved.gap_minutes is None
    assert saved.scheduled_tasks == actual.scheduled_tasks


@pytest.mark.parametrize("external", ["busy", "used"])
def test_unreconciled_external_deductions_cannot_prove_capacity_gap(planning_examples, external):
    ctx, request, ports, _, _ = planning_setup(planning_examples)
    scheduler_result(ports, feasibility="not_found")
    normalized = ports.data.normalize_plan.return_value
    last_window = normalized.availability[-1]
    if external == "busy":
        changes = {
            "fixed_busy_windows": [
                BusyWindow(
                    start_at=last_window.end_at - timedelta(minutes=20),
                    end_at=last_window.end_at,
                    counts_toward_daily_limit=False,
                )
            ]
        }
    else:
        changes = {"fixed_daily_used": [UsedDay(date=last_window.end_at.date(), used_minutes=20)]}
    ports.data.normalize_plan.return_value = normalized.model_copy(update=changes)
    actual = ports.scheduler.schedule_tasks.return_value
    ports.scheduler.schedule_tasks.return_value = actual.model_copy(
        update={"feasibility": "proven_insufficient", "gap_minutes": 15}
    )

    result = asyncio.run(run_workflow(ctx, request, ports))

    assert isinstance(result, WorkflowSucceeded)
    saved = ports.publication.save_plan_draft.await_args.args[2]
    assert (saved.feasibility, saved.gap_minutes) == ("not_found", None)


def test_equal_window_union_can_be_returned_in_a_different_shape(planning_examples):
    ctx, request, ports, _, _ = planning_setup(planning_examples)
    scheduler_result(ports)
    normalized = ports.data.normalize_plan.return_value
    (original,) = normalized.availability
    parts = [
        TimeWindow(start_at=original.start_at + timedelta(minutes=30), end_at=original.end_at),
        TimeWindow(start_at=original.start_at, end_at=original.start_at + timedelta(minutes=60)),
    ]
    ports.data.normalize_plan.return_value = normalized.model_copy(update={"availability": parts})

    assert isinstance(asyncio.run(run_workflow(ctx, request, ports)), WorkflowSucceeded)


def test_normalizer_cannot_modify_the_snapshot_used_for_reconciliation(planning_examples):
    ctx, request, ports, _, _ = planning_setup(planning_examples)
    scheduler_result(ports, feasibility="proven_insufficient")
    normalized = ports.data.normalize_plan.return_value

    async def normalize(sent_ctx, input_copy, output):
        input_copy.daily_limits[0].max_minutes = 50
        return normalized.model_copy(update={"daily_limits": input_copy.daily_limits})

    ports.data.normalize_plan.side_effect = normalize
    result = asyncio.run(run_workflow(ctx, request, ports))

    assert isinstance(result, WorkflowFailed)
    assert result.error.stage == "validate_tasks"
    ports.scheduler.schedule_tasks.assert_not_called()
    ports.publication.save_plan_draft.assert_not_awaited()


def test_scheduler_cannot_mutate_the_reconciled_input_to_fabricate_a_gap(planning_examples):
    ctx, request, ports, _, _ = planning_setup(planning_examples)
    scheduler_result(ports, feasibility="not_found")
    result_from_scheduler = ports.scheduler.schedule_tasks.return_value

    def deceptive_scheduler(input_copy):
        input_copy.daily_limits[0].max_minutes = 60
        return result_from_scheduler.model_copy(
            update={"feasibility": "proven_insufficient", "gap_minutes": 15}
        )

    ports.scheduler.schedule_tasks.side_effect = deceptive_scheduler

    assert isinstance(asyncio.run(run_workflow(ctx, request, ports)), WorkflowSucceeded)
    saved_input, saved_result = ports.publication.save_plan_draft.await_args.args[1:3]
    assert saved_input.daily_limits[0].max_minutes == 80
    assert (saved_result.feasibility, saved_result.gap_minutes) == ("not_found", None)


def test_capacity_proof_uses_local_days_and_every_deadline_prefix(planning_examples):
    _, _, ports, _, _ = planning_setup(planning_examples)
    normalized = ports.data.normalize_plan.return_value
    time = datetime.fromisoformat
    # The first 45 minutes must fit before 00:15. Full capacity by the second exam is 75.
    start = time("2026-12-06T23:45:00+08:00")
    first_deadline = time("2026-12-07T00:15:00+08:00")
    second_deadline = time("2026-12-07T01:15:00+08:00")
    first, second = normalized.courses
    case = normalized.model_copy(
        update={
            "planning_start_at": start,
            "courses": [
                first.model_copy(update={"exam_at": first_deadline}),
                second.model_copy(update={"exam_at": second_deadline}),
            ],
            "availability": [
                TimeWindow(start_at=start, end_at=first_deadline),
                TimeWindow(start_at=start + timedelta(minutes=10), end_at=second_deadline),
            ],
            "daily_limits": [
                DayLimit(date=start.date(), max_minutes=15),
                DayLimit(date=second_deadline.date(), max_minutes=60),
            ],
        }
    )
    assert has_verified_capacity_gap(case, 15)
    assert not has_verified_capacity_gap(case, 14)
    assert not has_verified_capacity_gap(
        case.model_copy(update={"daily_limits": case.daily_limits[:1]}), 15
    )


def test_external_busy_window_that_does_not_change_the_gap_allows_proof(planning_examples):
    _, _, ports, _, _ = planning_setup(planning_examples)
    scheduler_result(ports, feasibility="proven_insufficient")
    normalized = ports.data.normalize_plan.return_value
    end = normalized.availability[0].end_at
    busy = BusyWindow(
        start_at=end,
        end_at=end + timedelta(minutes=15),
        counts_toward_daily_limit=False,
    )
    case = normalized.model_copy(update={"fixed_busy_windows": [busy]})
    assert has_verified_capacity_gap(case, 15)


def test_capacity_proof_rounds_current_time_up_to_the_next_minute(planning_examples):
    _, _, ports, _, _ = planning_setup(planning_examples)
    scheduler_result(ports, feasibility="proven_insufficient")
    normalized = ports.data.normalize_plan.return_value
    case = normalized.model_copy(
        update={"now_at": normalized.planning_start_at + timedelta(seconds=1)}
    )
    assert has_verified_capacity_gap(case, 16)
    assert not has_verified_capacity_gap(case, 15)


def test_study_sessions_split_long_work_and_add_optional_recall(planning_examples):
    from app.application.agents.planning.sessions import study_sessions

    snapshot, output = planning_examples[:2]
    task = output.tasks[0].model_copy(update={"estimated_minutes": 85, "dependency_keys": []})
    snapshot = snapshot.model_copy(update={"preferred_task_minutes": 30})
    result = study_sessions(snapshot, output.model_copy(update={"tasks": [task]}))
    assert [t.estimated_minutes for t in result.tasks] == [30, 30, 25]
    assert result.tasks[-1].local_key == task.local_key
    assert result.tasks[-1].dependency_keys == [result.tasks[1].local_key]
    start = snapshot.now_at.replace(hour=8, minute=0, second=0, microsecond=0) + timedelta(days=1)
    days = [start + timedelta(days=i) for i in range(5)]
    snapshot = snapshot.model_copy(
        update={
            "planning_start_at": start,
            "daily_limits": [DayLimit(date=d.date(), max_minutes=120) for d in days],
            "availability": [TimeWindow(start_at=d, end_at=d + timedelta(hours=2)) for d in days],
            "courses": [
                c.model_copy(update={"exam_at": start + timedelta(days=6)})
                for c in snapshot.courses
            ],
            "mastery": [],
        }
    )
    task = task.model_copy(update={"estimated_minutes": 30, "required": True})
    base = output.model_copy(update={"tasks": [task]})
    recall = study_sessions(snapshot, base).tasks[1]
    assert not recall.required and recall.dependency_keys == [task.local_key]
    assert (
        study_sessions(snapshot.model_copy(update={"user_instruction": "关闭智能间隔复习"}), base)
        == base
    )
