from collections.abc import Iterable

from sqlalchemy.ext.asyncio import AsyncSession

from app.application.schemas.api.generated import PlanImpact, StudyTask
from app.infrastructure.db.repositories.plan_data import active_version, stored_tasks, task_progress

_AVAILABILITY_CONFLICTS = {
    "BEFORE_START",
    "OUTSIDE_AVAILABILITY",
    "DAILY_LIMIT_EXCEEDED",
    "DEPENDENCY_UNMET",
}


def planning_input_impact(
    keys: Iterable[str] = (), *, review_suggested: bool = False
) -> PlanImpact:
    affected = sorted(set(keys))
    review = review_suggested or bool(affected)
    return PlanImpact(
        review_suggested=review,
        affected_task_keys=affected,
        reasons=["PLANNING_INPUT_CHANGED"] if review else [],
    )


def availability_plan_impact(before: list[StudyTask], after: list[StudyTask]) -> PlanImpact:
    previous = {task.task_key: set(task.execution_reasons) for task in before}
    return planning_input_impact(
        task.task_key
        for task in after
        if task.status != "completed"
        and not task.overdue
        and (set(task.execution_reasons) & _AVAILABILITY_CONFLICTS)
        - previous.get(task.task_key, set())
    )


async def unfinished_course_tasks(
    database: AsyncSession, user_id: str, course_id: str
) -> list[StudyTask]:
    plan = await active_version(database, user_id)
    if plan is None or course_id not in plan.course_ids:
        return []
    progress = await task_progress(database, user_id)
    return [
        task
        for task in stored_tasks(plan)
        if task.course_id == course_id
        and (record.status if (record := progress.get(task.task_key)) else task.status)
        != "completed"
    ]
