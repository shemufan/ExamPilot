from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

import pytest
from pydantic import ValidationError

from app.domain.scheduling import schedule_tasks, validate_schedule
from app.domain.scheduling.availability import expand_availability
from app.domain.scheduling.schemas import ScheduleInput, TimeWindow


def _input(*, slots=None, limits=None, edits=None, busy=(), completed=(), used=()):
    tasks = [
        {
            "task_key": key,
            "course_id": course,
            "knowledge_point_ids": [key],
            "title": key,
            "kind": "review",
            "reason": "Exam review",
            "required": True,
            "estimated_minutes": minutes,
            "priority": 3,
            "mastery_score": 40.0,
            "dependency_task_keys": [],
            "fixed_start_at": None,
            "blocked_reason": None,
        }
        for key, course, minutes in [("task_a", "course_a", 45), ("task_b", "course_b", 30)]
        if key not in {task["task_key"] for task in completed}
    ]
    for task in tasks:
        task.update((edits or {}).get(task["task_key"], {}))
    return ScheduleInput(
        schema_version="1.0",
        timezone="UTC",
        now_at=_at(18, 59, 59),
        planning_start_at=_at(19, 0),
        courses=[
            {"course_id": key, "exam_at": _at(*exam), "priority": 3}
            for key, exam in [("course_a", (21, 0)), ("course_b", (22, 0))]
        ],
        availability=[
            {"start_at": start, "end_at": end}
            for start, end in ([(_at(19, 0), _at(21, 0))] if slots is None else slots)
        ],
        daily_limits=[{"date": date(2026, 12, 8), "max_minutes": 120}]
        if limits is None
        else limits,
        tasks=tasks,
        completed_tasks=list(completed),
        fixed_busy_windows=list(busy),
        fixed_daily_used=list(used),
    )


def _at(hour, minute, second=0):
    return datetime(2026, 12, 8, hour, minute, second, tzinfo=UTC)


def test_deterministic_placement_depends_on_fixed_reservations_and_original_constraints():
    data = _input(
        edits={
            "task_b": {"fixed_start_at": _at(19, 15)},
            "task_a": {"dependency_task_keys": ["task_b"]},
        }
    )
    result = schedule_tasks(data)
    assert result.feasibility == "feasible"
    assert [(item.task_key, item.start_at) for item in result.scheduled_tasks] == [
        ("task_b", _at(19, 15)),
        ("task_a", _at(19, 45)),
    ]
    assert schedule_tasks(data.model_copy(update={"tasks": data.tasks[::-1]})) == result
    changed = [
        result.scheduled_tasks[0],
        result.scheduled_tasks[1].model_copy(
            update={"start_at": _at(19, 30), "end_at": _at(20, 15)}
        ),
    ]
    assert {item.code for item in validate_schedule(data, changed).violations} == {
        "TASK_OVERLAP",
        "DEPENDENCY_UNMET",
    }


@pytest.mark.parametrize(
    ("slots", "feasibility", "gap"),
    [
        ([(_at(19, 0), _at(20, 0))], "proven_insufficient", 15),
        ([(_at(19, 0), _at(19, 40)), (_at(20, 0), _at(20, 40))], "not_found", None),
    ],
)
def test_capacity_proof_is_distinct_from_fragmentation(slots, feasibility, gap):
    data = _input(slots=slots)
    result = schedule_tasks(data)
    assert (result.feasibility, result.gap_minutes) == (feasibility, gap)
    assert not validate_schedule(data, result.scheduled_tasks).valid


def test_busy_union_counts_once_and_exact_exam_end_is_valid():
    busy = [
        {"start_at": _at(19, 0), "end_at": _at(19, 20), "counts_toward_daily_limit": True},
        {"start_at": _at(19, 10), "end_at": _at(19, 30), "counts_toward_daily_limit": True},
    ]
    data = _input(
        slots=[(_at(19, 0), _at(21, 0))],
        busy=busy,
        limits=[{"date": date(2026, 12, 8), "max_minutes": 105}],
        edits={"task_a": {"fixed_start_at": _at(20, 15)}},
    )
    result = schedule_tasks(data)
    assert result.feasibility == "feasible"
    assert result.scheduled_tasks[-1].end_at == data.courses[0].exam_at


def test_optional_cannot_make_an_otherwise_feasible_schedule_fail():
    data = _input(
        slots=[(_at(19, 0), _at(19, 45))],
        edits={
            "task_b": {"kind": "optional_diagnostic", "required": False},
        },
    )
    result = schedule_tasks(data)
    assert result.feasibility == "feasible"
    assert [item.task_key for item in result.unscheduled_tasks] == ["task_b"]
    assert result.violations == []


def test_fixed_conflicts_and_cycles():
    data = _input(
        edits={"task_a": {"fixed_start_at": _at(19, 0)}, "task_b": {"fixed_start_at": _at(19, 0)}}
    )
    result = schedule_tasks(data)
    assert result.feasibility == "not_found"
    assert {item.reason_code for item in result.unscheduled_tasks} == {"FIXED_SLOT_CONFLICT"}
    with pytest.raises(ValidationError, match="DEPENDENCY_CYCLE"):
        _input(
            edits={
                "task_a": {"dependency_task_keys": ["task_b"]},
                "task_b": {"dependency_task_keys": ["task_a"]},
            }
        )


def test_completed_predecessor_is_rounded_up_to_a_whole_minute():
    data = _input(
        completed=[{"task_key": "task_b", "completed_at": _at(19, 0, 1)}],
        edits={
            "task_a": {
                "dependency_task_keys": ["task_b"],
                "estimated_minutes": 20,
                "mastery_score": None,
            }
        },
    )
    (slot,) = schedule_tasks(data).scheduled_tasks
    assert (slot.task_key, slot.start_at, slot.end_at) == ("task_a", _at(19, 1), _at(19, 21))


def test_evidenced_mastery_has_priority_over_unknown_when_deadlines_match():
    data = _input(edits={"task_a": {"mastery_score": None}})
    data.courses[1].exam_at = data.courses[0].exam_at
    assert [slot.task_key for slot in schedule_tasks(data).scheduled_tasks] == ["task_b", "task_a"]


def test_required_task_cannot_depend_indirectly_on_optional_diagnostic():
    data = _input().model_dump()
    required, middle = data["tasks"]
    required["dependency_task_keys"] = ["task_b"]
    middle.update(required=False, dependency_task_keys=["diagnostic"])
    data["tasks"].append(
        middle
        | {
            "task_key": "diagnostic",
            "kind": "optional_diagnostic",
            "dependency_task_keys": [],
        }
    )
    with pytest.raises(ValidationError, match="optional diagnostic"):
        ScheduleInput.model_validate(data)


def test_cross_midnight_enforces_both_daily_limits():
    tomorrow = datetime(2026, 12, 9, tzinfo=UTC)
    data = _input(
        slots=[(_at(23, 45), tomorrow.replace(minute=15))],
        edits={"task_a": {"estimated_minutes": 30, "fixed_start_at": _at(23, 45)}},
        completed=[{"task_key": "task_b", "completed_at": _at(19, 0)}],
        limits=[
            {"date": _at(19, 0).date(), "max_minutes": 15},
            {"date": tomorrow.date(), "max_minutes": 15},
        ],
    )
    data.courses[0].exam_at = tomorrow.replace(hour=10)
    good = schedule_tasks(data)
    assert good.feasibility == "feasible"
    data.daily_limits[1].max_minutes = 14
    assert "DAILY_LIMIT_EXCEEDED" in {
        item.code for item in validate_schedule(data, good.scheduled_tasks).violations
    }
    assert schedule_tasks(data).unscheduled_tasks[0].reason_code == "FIXED_SLOT_CONFLICT"


def test_cross_midnight_search_keeps_earliest_feasible_start():
    tomorrow = datetime(2026, 12, 9, tzinfo=UTC)
    data = _input(
        slots=[(_at(23, 30), tomorrow.replace(minute=30))],
        edits={"task_a": {"estimated_minutes": 30}},
        completed=[{"task_key": "task_b", "completed_at": _at(19, 0)}],
        limits=[
            {"date": _at(19, 0).date(), "max_minutes": 10},
            {"date": tomorrow.date(), "max_minutes": 20},
        ],
    )
    data.courses[0].exam_at = tomorrow.replace(hour=10)
    (slot,) = schedule_tasks(data).scheduled_tasks
    assert (slot.start_at, slot.end_at) == (_at(23, 50), tomorrow.replace(minute=20))


def test_availability_resolves_fall_back_and_rejects_nonexistent_wall_time():
    fall_start = datetime(2026, 11, 1, 4, tzinfo=UTC)
    fall_end = datetime(2026, 11, 1, 10, tzinfo=UTC)
    windows, _ = expand_availability(
        "America/New_York", fall_start, fall_end, 180, {7: [("01:30", "02:30")]}, {}
    )
    assert (windows[0].start_at.hour, windows[0].end_at.hour) == (5, 7)
    zone = ZoneInfo("America/New_York")
    repeated_hour = TimeWindow(
        start_at=datetime(2026, 11, 1, 1, 45, tzinfo=zone),
        end_at=datetime(2026, 11, 1, 1, 15, tzinfo=zone, fold=1),
    )
    assert repeated_hour.start_at.astimezone(UTC) < repeated_hour.end_at.astimezone(UTC)
    spring_start = datetime(2026, 3, 8, 5, tzinfo=UTC)
    spring_end = datetime(2026, 3, 8, 10, tzinfo=UTC)
    with pytest.raises(ValueError, match="nonexistent"):
        expand_availability(
            "America/New_York", spring_start, spring_end, 180, {7: [("02:30", "03:30")]}, {}
        )


def test_focus_follows_preference_across_courses_and_does_not_use_quota():
    data = _input(edits={"task_a": {"estimated_minutes": 30}})
    data.balanced = True
    data.focus_minutes = 60
    data.daily_limits[0].max_minutes = 90
    data.tasks.append(data.tasks[0].model_copy(update={"task_key": "task_c"}))
    result = schedule_tasks(data)
    assert [p.start_at for p in result.scheduled_tasks] == [_at(19, 0), _at(19, 30), _at(20, 10)]
    assert result.feasibility == "feasible"
    assert validate_schedule(data, result.scheduled_tasks).valid
    data.focus_minutes = 30
    assert [p.start_at for p in schedule_tasks(data).scheduled_tasks] == [
        _at(19, 0),
        _at(19, 40),
        _at(20, 20),
    ]
    assert not validate_schedule(data, result.scheduled_tasks).valid


def test_existing_gap_counts_and_reservations_keep_breaks():
    data = _input(slots=[(_at(19, 0), _at(19, 45)), (_at(20, 0), _at(21, 0))])
    data.focus_minutes = 45
    assert schedule_tasks(data).scheduled_tasks[-1].start_at == _at(20, 0)
    data = _input(
        edits={"task_a": {"estimated_minutes": 35}, "task_b": {"fixed_start_at": _at(19, 40)}}
    )
    data.focus_minutes = 45
    assert schedule_tasks(data).scheduled_tasks[-1].start_at == _at(20, 20)


def test_balance_and_recall_dates_preserve_dependencies():
    from datetime import timedelta

    data = _input()
    data.balanced = data.spaced = True
    data.focus_minutes = 45
    days = [timedelta(days=i) for i in range(4)]
    for c in data.courses:
        c.exam_at += days[-1]
    data.availability = [TimeWindow(start_at=_at(19, 0) + d, end_at=_at(21, 0) + d) for d in days]
    data.daily_limits = [
        data.daily_limits[0].model_copy(update={"date": _at(19, 0).date() + d}) for d in days
    ]
    data.tasks[1].dependency_task_keys = ["task_a"]
    data.tasks[1].knowledge_point_ids = ["task_a"]
    result = schedule_tasks(data)
    assert result.scheduled_tasks[1].start_at == _at(19, 0) + days[1]
    data.tasks[1].knowledge_point_ids = ["task_b"]
    data.review_dates = {"task_b": (_at(19, 0) + days[2]).date()}
    assert schedule_tasks(data).scheduled_tasks[1].start_at == _at(19, 0) + days[2]
    data.review_dates = {}
    data.tasks = [
        data.tasks[0].model_copy(
            update={"task_key": f"item_{i}", "knowledge_point_ids": [f"point_{i}"]}
        )
        for i in range(4)
    ]
    result = schedule_tasks(data)
    assert len({p.start_at.date() for p in result.scheduled_tasks}) == 4
    assert schedule_tasks(data.model_copy(update={"tasks": data.tasks[::-1]})) == result


def test_rest_only_shortfall_is_not_proof_of_missing_study_minutes():
    data = _input(slots=[(_at(19, 0), _at(20, 15))])
    data.focus_minutes = 45
    assert schedule_tasks(data).feasibility == "not_found"
    data.focus_minutes = 0
    assert schedule_tasks(data).feasibility == "feasible"
