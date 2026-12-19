from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from itertools import batched, groupby

from app.application.errors import ContractError
from app.application.schemas.agent import PlanningInput, PlanningOutput
from app.application.schemas.agent.planning import TaskCandidate

from .validation import validate_output, validate_scope

_POINTS_PER_BATCH = 20
_DESCRIPTION_LIMIT = 240


@dataclass(frozen=True)
class InitialPlanBatch:
    snapshot: PlanningInput
    point_ids: dict[str, str]


def should_batch_initial_plan(snapshot: PlanningInput) -> bool:
    return (
        snapshot.mode == "initial"
        and len(snapshot.required_knowledge_point_ids) > _POINTS_PER_BATCH
    )


def initial_plan_batches(snapshot: PlanningInput) -> Iterator[InitialPlanBatch]:
    validate_scope(snapshot, allowed_new_points=None)
    required = set(snapshot.required_knowledge_point_ids)
    mastery = {item.knowledge_point_id: item for item in snapshot.mastery}
    for course in snapshot.courses:
        points = sorted(
            (point for point in course.knowledge_points if point.knowledge_point_id in required),
            key=lambda point: (point.chapter, point.title.casefold(), point.knowledge_point_id),
        )
        for group in batched(points, _POINTS_PER_BATCH):
            aliases = {f"p{i}": point.knowledge_point_id for i, point in enumerate(group, 1)}
            compact_points = []
            compact_mastery = []
            for alias, point in zip(aliases, group, strict=True):
                compact_points.append(
                    point.model_copy(
                        update={
                            "knowledge_point_id": alias,
                            "description": point.description[:_DESCRIPTION_LIMIT].rstrip(),
                        }
                    )
                )
                compact_mastery.append(
                    mastery[point.knowledge_point_id].model_copy(
                        update={"knowledge_point_id": alias}
                    )
                )
            part = snapshot.model_copy(
                update={
                    "courses": [course.model_copy(update={"knowledge_points": compact_points})],
                    "mastery": compact_mastery,
                    "required_knowledge_point_ids": list(aliases),
                }
            )
            yield InitialPlanBatch(part, aliases)


def chapter_groups(snapshot: PlanningInput) -> list[list[str]]:
    """Keep contiguous chapter sections together within the candidate size limit."""
    (course,) = snapshot.courses
    return [
        [point.knowledge_point_id for point in section]
        for _, points in groupby(course.knowledge_points, key=lambda point: point.chapter)
        for section in batched(points, 20)
    ]


def rebuild_review_batch(snapshot: PlanningInput) -> PlanningOutput:
    """Discard all rejected suggestions, including their titles, times and dependencies."""
    (course,) = snapshot.courses
    points = {p.knowledge_point_id: p for p in course.knowledge_points}
    tasks = []
    for index, ids in enumerate(chapter_groups(snapshot), 1):
        first = points[ids[0]]
        topic = first.title if len(ids) == 1 else f"{first.chapter} · {first.title}等{len(ids)}项"
        tasks.append(
            TaskCandidate(
                local_key=f"review_{index}",
                existing_task_key=None,
                course_id=course.course_id,
                knowledge_point_ids=ids,
                title=f"复习：{topic}"[:120],
                kind="review",
                estimated_minutes=snapshot.preferred_task_minutes,
                priority=course.priority,
                reason=(
                    f"系统按章节编排本组 {len(ids)} 个知识点，"
                    f"采用课程优先级 {course.priority} 和设定的单次复习时长。"
                ),
                dependency_keys=[],
                required=True,
            )
        )
    return PlanningOutput(
        schema_version="1.0",
        tasks=tasks,
        adjustment_reason=None if snapshot.mode == "initial" else "按章节补齐待复习知识点。",
    )


def merge_initial_batches(
    snapshot: PlanningInput, results: Iterable[tuple[InitialPlanBatch, PlanningOutput]]
) -> PlanningOutput:
    tasks = []
    summaries: list[str] = []
    steps: list[str] = []
    seen_steps: set[str] = set()
    for batch_number, (batch, output) in enumerate(results, 1):
        validate_output(
            batch.snapshot,
            validate_scope(batch.snapshot, allowed_new_points=None),
            output,
        )
        if output.strategy_summary and output.strategy_summary not in summaries:
            summaries.append(output.strategy_summary)
        for step in output.thinking_steps:
            if step not in seen_steps and len(steps) < 8:
                seen_steps.add(step)
                steps.append(step)
        # Each batch has a separate key space. Resolve aliases before normalizing sources.
        keys = {
            task.local_key: f"batch_{batch_number}_task_{i}"
            for i, task in enumerate(output.tasks, 1)
        }
        for task in output.tasks:
            tasks.append(
                task.model_copy(
                    update={
                        "local_key": keys[task.local_key],
                        "knowledge_point_ids": [
                            batch.point_ids[key] for key in task.knowledge_point_ids
                        ],
                        "dependency_keys": [keys[key] for key in task.dependency_keys],
                    }
                )
            )
    if len(tasks) > 200:
        raise ContractError(
            "MODEL_OUTPUT_INVALID",
            "规划候选任务超过上限。",
            details={"reason": "planning_too_many_tasks", "actual": len(tasks), "expected": 200},
        )
    merged_summary = " ".join(summaries)[:1000] if summaries else None
    output = PlanningOutput(
        schema_version="1.0",
        tasks=tasks,
        adjustment_reason=None if snapshot.mode == "initial" else "补齐尚未覆盖的知识点。",
        strategy_summary=merged_summary,
        thinking_steps=steps,
    )
    validate_output(snapshot, validate_scope(snapshot, allowed_new_points=None), output)
    return output
