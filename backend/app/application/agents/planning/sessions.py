"""Deterministic post-processing of new study tasks only."""

from collections import Counter
from itertools import count
from zoneinfo import ZoneInfo

from app.application.schemas.agent import PlanningInput, PlanningOutput
from app.domain.scheduling.constraints import day_minutes


def study_sessions(snapshot: PlanningInput, output: PlanningOutput) -> PlanningOutput:
    settings = (snapshot.user_instruction or "").splitlines()
    focus = snapshot.preferred_task_minutes
    used = (
        {t.local_key for t in output.tasks}
        | {t.task_key for t in snapshot.completed_tasks}
        | {t.task_key for t in snapshot.remaining_tasks}
    )
    keys = (f"session_{n}" for n in count(1) if f"session_{n}" not in used)
    free = 200 - len(output.tasks)
    tasks = []
    for task in output.tasks:
        minutes = task.estimated_minutes
        if task.existing_task_key or "关闭自动休息" in settings or minutes <= focus:
            tasks.append(task)
            continue
        parts = (minutes + focus - 1) // focus
        if parts - 1 > free:
            tasks.append(task)
            continue
        free -= parts - 1
        deps = task.dependency_keys
        for n in range(1, parts + 1):
            key = task.local_key if n == parts else next(keys)
            suffix = f"（{n}/{parts}）"
            tasks.append(
                task.model_copy(
                    update={
                        "local_key": key,
                        "dependency_keys": deps,
                        "title": task.title[: 120 - len(suffix)] + suffix,
                        "estimated_minutes": min(focus, minutes),
                    }
                )
            )
            minutes -= min(focus, minutes)
            deps = [key]

    # In initial plans reserve short, optional recalls only from spare capacity.
    # Already repeated points, prior tasks, new plans with little time: no duplicates.
    if snapshot.mode == "initial" and "关闭智能间隔复习" not in settings and free:
        zone = ZoneInfo(snapshot.timezone)
        capacity: Counter = Counter()
        for window in snapshot.availability:
            capacity.update(
                dict(
                    day_minutes(
                        max(window.start_at, snapshot.now_at, snapshot.planning_start_at),
                        window.end_at,
                        zone,
                    )
                )
            )
        daily = {d.date: min(d.max_minutes, capacity[d.date]) for d in snapshot.daily_limits}
        budget = sum(daily.values()) * 85 // 100 - sum(t.estimated_minutes for t in tasks)
        if "关闭自动休息" not in settings:
            budget -= 10 * max(0, len(tasks) - sum(bool(m) for m in daily.values()))
        seen = Counter(k for t in tasks for k in t.knowledge_point_ids)
        exams = {c.course_id: c.exam_at.astimezone(zone).date() for c in snapshot.courses}
        scores = {m.knowledge_point_id: m.score for m in snapshot.mastery if m.score is not None}
        for t in sorted(
            tasks.copy(), key=lambda t: min(scores.get(k, 60) for k in t.knowledge_point_ids)
        ):
            if free <= 0 or budget < 10:
                break
            points = [k for k in t.knowledge_point_ids if seen[k] == 1 and scores.get(k, 60) < 90]
            if (
                not points
                or not t.required
                or t.estimated_minutes < 20
                or sum(1 for d, m in daily.items() if d < exams[t.course_id] and m >= 10) < 3
            ):
                continue
            tasks.append(
                t.model_copy(
                    update={
                        "local_key": next(keys),
                        "title": "↻ " + t.title[:118],
                        "knowledge_point_ids": points,
                        "estimated_minutes": 10,
                        "dependency_keys": [t.local_key],
                        "kind": "review",
                        "required": False,
                        "reason": "间隔巩固：先独立回忆，再核对原文和错题。",
                    }
                )
            )
            free -= 1
            budget -= 20
    return output.model_copy(update={"tasks": tasks})
