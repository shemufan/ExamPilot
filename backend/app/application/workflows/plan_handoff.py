from collections import Counter

from app.application.agents.planning.dependencies import confirmed_predecessors
from app.application.schemas.agent import PlanningInput, PlanningOutput
from app.application.schemas.agent.planning import TaskCandidate
from app.domain.scheduling.schemas import ScheduleInput, ScheduleTask

from .common import WorkflowIssue
from .plan_capacity import window_union


def _new_task_identity(task: TaskCandidate | ScheduleTask) -> tuple:
    return (
        task.course_id,
        tuple(sorted(task.knowledge_point_ids)),
        task.kind,
        task.required,
        task.estimated_minutes,
        task.title,
        task.reason,
        task.priority,
    )


def _check_capacity_inputs(snapshot: PlanningInput, schedule: ScheduleInput) -> None:
    if (
        {course.course_id: course.exam_at for course in snapshot.courses}
        != {course.course_id: course.exam_at for course in schedule.courses}
        or snapshot.timezone != schedule.timezone
        or snapshot.now_at != schedule.now_at
        or snapshot.planning_start_at != schedule.planning_start_at
        or window_union(snapshot.availability) != window_union(schedule.availability)
        or {day.date: day.max_minutes for day in snapshot.daily_limits}
        != {day.date: day.max_minutes for day in schedule.daily_limits}
    ):
        raise WorkflowIssue("INTERNAL_ERROR", "规划归一化改变了权威快照的容量输入。")


def _check_required_coverage(snapshot: PlanningInput, schedule: ScheduleInput) -> None:
    point_courses = {
        point.knowledge_point_id: course.course_id
        for course in snapshot.courses
        for point in course.knowledge_points
    }
    covered = {
        point_id
        for task in schedule.tasks
        if task.required and task.kind in {"review", "practice"}
        for point_id in task.knowledge_point_ids
        if point_courses.get(point_id) == task.course_id
    }
    if not covered.issuperset(snapshot.required_knowledge_point_ids):
        raise WorkflowIssue("INTERNAL_ERROR", "规划归一化遗漏了仍待覆盖的必做知识点。")


def check_plan_handoff(
    snapshot: PlanningInput, output: PlanningOutput, schedule: ScheduleInput
) -> None:
    _check_capacity_inputs(snapshot, schedule)
    _check_required_coverage(snapshot, schedule)
    completed = {task.task_key: task for task in snapshot.completed_tasks}
    if completed != {task.task_key: task for task in schedule.completed_tasks}:
        raise WorkflowIssue("INTERNAL_ERROR", "规划归一化改变了已完成任务历史。")

    tasks = {task.task_key: task for task in schedule.tasks}
    excluded = set(snapshot.excluded_task_keys)
    if tasks.keys() & excluded:
        raise WorkflowIssue("INTERNAL_ERROR", "规划归一化恢复了已排除任务。")
    old_keys = set()
    expected_new = Counter()
    for candidate in output.tasks:
        key = candidate.existing_task_key
        if key is None:
            expected_new[_new_task_identity(candidate)] += 1
            continue
        old_keys.add(key)
        task = tasks.get(key)
        if task is None or (
            task.estimated_minutes != candidate.estimated_minutes
            or task.course_id != candidate.course_id
            or set(task.knowledge_point_ids) != set(candidate.knowledge_point_ids)
            or task.kind != candidate.kind
            or task.required != candidate.required
        ):
            raise WorkflowIssue("INTERNAL_ERROR", "规划归一化改变了旧任务身份或剩余工作。")
    actual_new = Counter(
        _new_task_identity(task) for key, task in tasks.items() if key not in old_keys
    )
    if actual_new != expected_new:
        raise WorkflowIssue("INTERNAL_ERROR", "规划归一化新增、替换或删除了候选任务。")

    remaining = {
        task.task_key: task for task in snapshot.remaining_tasks if task.task_key not in excluded
    }
    predecessors = confirmed_predecessors(
        remaining, set(completed) - excluded, snapshot.confirmed_dependencies
    )
    for successor, keys in predecessors.items():
        if successor not in tasks or not keys.issubset(tasks[successor].dependency_task_keys):
            raise WorkflowIssue("INTERNAL_ERROR", "规划归一化丢失了已确认的任务依赖。")
