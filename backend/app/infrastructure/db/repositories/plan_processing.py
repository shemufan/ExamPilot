from json import dumps
from uuid import UUID, uuid5

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from app.application.errors import ContractError
from app.application.schemas.agent import PlanningInput, PlanningOutput
from app.application.schemas.internal import (
    Checkpoint,
    InitialPlanWorkflowRequest,
    JobContext,
    PlanDraftResult,
    ReplanWorkflowRequest,
)
from app.application.workflows.capabilities import ReplanningSnapshot, StagePayload
from app.domain.contract_types import JobStage
from app.domain.scheduling.schemas import (
    ScheduleCourse,
    ScheduleInput,
    ScheduleResult,
    ScheduleTask,
)
from app.infrastructure.db.models.job import JobRow
from app.infrastructure.db.models.material_result import MaterialCheckpointRow
from app.infrastructure.db.models.plan import PlanDraftRow
from app.infrastructure.db.models.preferences import PreferencesRow
from app.infrastructure.db.models.user import UserRow
from app.infrastructure.db.repositories.material_jobs import PostgresMaterialJobs

from .plan_data import Timing, load_scope, schedule_input, timestamp, with_rhythm
from .plans import new_draft

_STAGE = "generate_tasks"


class PostgresPlanProcessing:
    def __init__(self, jobs: PostgresMaterialJobs) -> None:
        self.jobs = jobs

    async def workflow_request(
        self, ctx: JobContext
    ) -> InitialPlanWorkflowRequest | ReplanWorkflowRequest:
        async with self.jobs.sessions.begin() as database:
            job, detail, _ = await self.jobs.lock_plan_input(database, ctx)
            if job.kind == "plan_generation" or detail.scope_mode == "fresh":
                return InitialPlanWorkflowRequest(
                    kind="plan_generation",
                    mode="initial",
                    course_ids=detail.course_ids,
                    base_plan_version_id=None,
                )
            return ReplanWorkflowRequest(
                kind="replan",
                mode="replan",
                course_ids=detail.course_ids,
                base_plan_version_id=detail.base_version_id,
            )

    async def _snapshot(
        self,
        ctx: JobContext,
        course_ids: list[str],
        base_id: str | None,
        mode: str,
    ) -> tuple[PlanningInput, frozenset[str]]:
        async with self.jobs.sessions.begin() as database:
            _, detail, now = await self.jobs.lock_plan_input(database, ctx)
            snapshot = PlanningInput.model_validate_json(dumps(detail.snapshot))
            expected_base = None if detail.scope_mode == "fresh" else detail.base_version_id
            if (
                course_ids != detail.course_ids
                or base_id != expected_base
                or mode != snapshot.mode
                or any(course.exam_at <= now for course in snapshot.courses)
            ):
                raise ContractError("INPUT_CHANGED", "规划任务所见的快照已失效。")
            return snapshot, frozenset(detail.allowed_new_point_ids)

    async def load_planning_input(
        self,
        ctx: JobContext,
        course_ids: list[str],
        base_plan_version_id: str | None,
        mode: str,
    ) -> PlanningInput:
        snapshot, _ = await self._snapshot(ctx, course_ids, base_plan_version_id, mode)
        return snapshot

    async def load_replanning_snapshot(
        self,
        ctx: JobContext,
        course_ids: list[str],
        base_plan_version_id: str,
    ) -> ReplanningSnapshot:
        snapshot, allowed = await self._snapshot(ctx, course_ids, base_plan_version_id, "replan")
        return ReplanningSnapshot(snapshot, allowed)

    async def normalize_plan(
        self,
        ctx: JobContext,
        input: PlanningInput,
        output: PlanningOutput,
    ) -> ScheduleInput:
        async with self.jobs.sessions.begin() as database:
            _, detail, _ = await self.jobs.lock_plan_input(database, ctx)
            if input != PlanningInput.model_validate_json(dumps(detail.snapshot)):
                raise ContractError("INPUT_CHANGED", "候选任务的规划快照已变化。")
            scope = await load_scope(database, ctx.user_id, detail.course_ids)
            preferences = await database.get(PreferencesRow, ctx.user_id)
            sprint = preferences.auto_sprint_days if preferences else 3
        scores = {item.knowledge_point_id: item.score for item in input.mastery}
        keys = {
            task.local_key: task.existing_task_key or str(uuid5(UUID(ctx.job_id), task.local_key))
            for task in output.tasks
        }
        tasks = []
        for candidate in output.tasks:
            point_ids = sorted(candidate.knowledge_point_ids)
            mastery = [scores[point] for point in point_ids if scores[point] is not None]
            tasks.append(
                ScheduleTask(
                    **candidate.model_dump(
                        exclude={
                            "local_key",
                            "existing_task_key",
                            "dependency_keys",
                            "knowledge_point_ids",
                        }
                    ),
                    task_key=keys[candidate.local_key],
                    knowledge_point_ids=point_ids,
                    mastery_score=min(mastery) if mastery else None,
                    dependency_task_keys=sorted(
                        keys.get(key, key) for key in candidate.dependency_keys
                    ),
                    fixed_start_at=None,
                    blocked_reason=None
                    if all(scope.source_available(point, candidate.kind) for point in point_ids)
                    else "SOURCE_UNAVAILABLE",
                )
            )
        data = schedule_input(
            [
                ScheduleCourse(
                    course_id=course.course_id, exam_at=course.exam_at, priority=course.priority
                )
                for course in input.courses
            ],
            Timing(input.timezone, input.planning_start_at, input.availability, input.daily_limits),
            input.now_at,
            tasks,
            input.completed_tasks,
        )

        return with_rhythm(
            data, scope, input.preferred_task_minutes, sprint, input.user_instruction
        )

    async def check_job(self, ctx: JobContext) -> None:
        async with self.jobs.sessions.begin() as database:
            await self.jobs.lock_plan_input(database, ctx)

    async def load_checkpoint(
        self, ctx: JobContext, stage: str, input_hash: str
    ) -> Checkpoint | None:
        async with self.jobs.sessions.begin() as database:
            await self.jobs.lock_plan_input(database, ctx)
            row = await database.get(MaterialCheckpointRow, (ctx.job_id, stage, input_hash))
            if stage != _STAGE or row is None or row.completed_at is None:
                return None
            return Checkpoint(
                stage=_STAGE,
                input_hash=input_hash,
                payload_ref=input_hash,
                completed_at=timestamp(row.completed_at),
                generation=row.generation,
            )

    async def store_stage_payload(
        self,
        ctx: JobContext,
        stage: JobStage,
        input_hash: str,
        payload: StagePayload,
    ) -> str:
        if stage != _STAGE or not isinstance(payload, PlanningOutput):
            raise ContractError("INTERNAL_ERROR", "规划检查点载荷与阶段不符。")
        async with self.jobs.sessions.begin() as database:
            await self.jobs.lock_plan_input(database, ctx)
            value = payload.model_dump(mode="json")
            await database.execute(
                insert(MaterialCheckpointRow)
                .values(
                    job_id=ctx.job_id,
                    stage=stage,
                    input_hash=input_hash,
                    generation=ctx.generation,
                    payload=value,
                    completed_at=None,
                )
                .on_conflict_do_update(
                    index_elements=["job_id", "stage", "input_hash"],
                    set_={"generation": ctx.generation, "payload": value, "completed_at": None},
                )
            )
        return input_hash

    async def save_checkpoint(self, ctx: JobContext, checkpoint: Checkpoint) -> None:
        async with self.jobs.sessions.begin() as database:
            await self.jobs.lock_plan_input(database, ctx)
            row = await database.get(
                MaterialCheckpointRow, (ctx.job_id, checkpoint.stage, checkpoint.input_hash)
            )
            if (
                checkpoint.stage != _STAGE
                or row is None
                or row.generation != ctx.generation
                or checkpoint.payload_ref != row.input_hash
            ):
                raise ContractError("INPUT_CHANGED", "规划检查点已变化。")
            row.completed_at = checkpoint.completed_at

    async def load_stage_payload(
        self, ctx: JobContext, checkpoint: Checkpoint
    ) -> PlanningOutput | None:
        if checkpoint.stage != _STAGE or checkpoint.payload_ref != checkpoint.input_hash:
            return None
        async with self.jobs.sessions.begin() as database:
            await self.jobs.lock_plan_input(database, ctx)
            row = await database.get(
                MaterialCheckpointRow, (ctx.job_id, _STAGE, checkpoint.input_hash)
            )
            if row is None or row.completed_at is None or row.generation != checkpoint.generation:
                return None
            try:
                return PlanningOutput.model_validate(row.payload)
            except ValidationError:
                return None

    async def save_plan_draft(
        self,
        ctx: JobContext,
        input: ScheduleInput,
        result: ScheduleResult,
        adjustment_reason: str | None,
        *,
        strategy_summary: str | None = None,
        thinking_steps: list[str] | None = None,
    ) -> PlanDraftResult:
        async with self.jobs.sessions.begin() as database:
            user = await database.get(UserRow, ctx.user_id, with_for_update=True)
            if user is None:
                raise ContractError("INPUT_CHANGED", "规划账号不存在。")
            slot = await self.jobs._slot(database, ctx.job_id)
            if slot is None:
                row = await database.scalar(
                    select(PlanDraftRow).where(
                        PlanDraftRow.job_id == ctx.job_id,
                        PlanDraftRow.user_id == ctx.user_id,
                    )
                )
                job = await database.get(JobRow, ctx.job_id)
                if (
                    row is not None
                    and job is not None
                    and job.status == "succeeded"
                    and job.generation == ctx.generation
                ):
                    return PlanDraftResult(type="plan_draft", draft_id=row.id, revision=1)
                raise ContractError("INPUT_CHANGED", "规划任务已失去发布资格。")
            job, detail, now = await self.jobs.lock_plan_input(database, ctx)
            scope = await load_scope(database, ctx.user_id, detail.course_ids)
            if set(scope.courses) != set(detail.course_ids) or any(
                course.exam_at is None or course.exam_at <= now for course in scope.courses.values()
            ):
                raise ContractError("INPUT_CHANGED", "规划任务的课程或考试已变化。")
            draft = new_draft(
                ctx.user_id,
                "initial" if detail.base_version_id is None else "replan",
                detail.course_ids,
                detail.input_revision,
                detail.base_version_id,
                input,
                result,
                scope,
                now,
                job_id=job.id,
                name=detail.plan_name,
                user_instruction=detail.user_instruction,
                strategy_summary=strategy_summary or adjustment_reason,
                thinking_steps=list(thinking_steps) if thinking_steps else None,
            )
            database.add(draft)
            self.jobs.publish_success(job, slot)
            return PlanDraftResult(type="plan_draft", draft_id=draft.id, revision=1)
