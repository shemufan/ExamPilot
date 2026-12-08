from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy.exc import InterfaceError, OperationalError
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.application.errors import ContractError
from app.application.schemas.api.generated import Course, Overview
from app.infrastructure.db.models.availability import AvailabilityRow
from app.infrastructure.db.repositories.account_sessions import (
    lock_account_for_session,
    lock_active_session,
    refresh_idle_expiration,
)
from app.infrastructure.db.repositories.jobs import active_jobs
from app.infrastructure.db.repositories.plan_data import active_version, load_scope, task_progress
from app.infrastructure.db.repositories.plans import (
    course_progress,
    current_plan_tasks,
    plan_version_summary,
)


class PostgresOverview:
    def __init__(self, sessions: async_sessionmaker) -> None:
        self.sessions = sessions

    async def get(self, token_hash: bytes) -> Overview:
        try:
            async with self.sessions.begin() as database:
                user = await lock_account_for_session(database, token_hash)
                session, now = await lock_active_session(database, token_hash)
                availability = await database.get(AvailabilityRow, user.id)
                zone = ZoneInfo(
                    availability.timezone if availability is not None else "Asia/Shanghai"
                )
                today = now.astimezone(zone).date()
                start = datetime.combine(today, time.min, zone).astimezone(UTC)
                end = datetime.combine(today + timedelta(days=1), time.min, zone).astimezone(UTC)

                scope = await load_scope(database, user.id)
                plan = await active_version(database, user.id)
                tasks = []
                if plan is not None:
                    progress = await task_progress(database, user.id)
                    tasks = await current_plan_tasks(database, plan, progress, scope, now)
                jobs = await active_jobs(database, user.id, now)
                refresh_idle_expiration(session, now)
                return Overview(
                    today=today,
                    input_revision=user.input_revision,
                    courses=[
                        Course.model_validate(course, from_attributes=True)
                        for course in scope.ordered_courses()
                    ],
                    current_plan=None if plan is None else plan_version_summary(plan),
                    today_tasks=[
                        task for task in tasks if task.start_at < end and task.end_at > start
                    ],
                    progress=course_progress(scope, tasks),
                    jobs=jobs,
                )
        except (InterfaceError, OperationalError):
            raise ContractError("SERVICE_UNAVAILABLE", "数据库暂不可用。", True) from None
