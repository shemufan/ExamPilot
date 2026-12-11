from datetime import UTC

from anyio.to_thread import run_sync
from pydantic import ValidationError
from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert

from app.application.agents.knowledge.question import sanitize_highlights, validate_answer
from app.application.errors import ContractError
from app.application.ports.materials import MaterialQueryEmbedding
from app.application.schemas.agent import QuestionInput, QuestionOutput
from app.application.schemas.agent.common import EvidenceChunk
from app.application.schemas.api.generated import (
    CourseEvidenceAnswer,
    GeneralExplanationAnswer,
    SourceRef,
)
from app.application.schemas.internal import (
    Checkpoint,
    CourseQuestionResult,
    JobContext,
    QuestionWorkflowRequest,
)
from app.application.workflows.capabilities import StagePayload
from app.domain.contract_types import JobStage
from app.infrastructure.db.models.course import CourseRow
from app.infrastructure.db.models.course_question import CourseQuestionRow
from app.infrastructure.db.models.job import JobRow, JobToolEvidenceRow
from app.infrastructure.db.models.material_result import MaterialCheckpointRow, MaterialChunkRow
from app.infrastructure.db.models.user import UserRow
from app.infrastructure.db.repositories.course_questions import course_question_sources
from app.infrastructure.db.repositories.material_jobs import PostgresMaterialJobs
from app.infrastructure.db.repositories.materials import published_chunk_query

_STAGE = "generate_answer"
_EVIDENCE_LIMIT = 5


class PostgresCourseQuestionProcessing:
    def __init__(self, jobs: PostgresMaterialJobs, embedder: MaterialQueryEmbedding) -> None:
        self.jobs = jobs
        self.embedder = embedder

    async def workflow_request(self, ctx: JobContext) -> QuestionWorkflowRequest:
        async with self.jobs.sessions.begin() as database:
            _, detail, course = await self.jobs.lock_course_question_input(database, ctx)
            return QuestionWorkflowRequest(
                kind="course_question", course_id=course.id, question=detail.question
            )

    async def check_job(self, ctx: JobContext) -> None:
        async with self.jobs.sessions.begin() as database:
            await self.jobs.lock_course_question_input(database, ctx)

    async def load_question_input(
        self, ctx: JobContext, course_id: str, question: str
    ) -> QuestionInput:
        async with self.jobs.sessions.begin() as database:
            _, detail, course = await self.jobs.lock_course_question_input(database, ctx)
            if (course.id, detail.question) != (course_id, question):
                raise ContractError("INPUT_CHANGED", "答疑的问题或所属课程已变化。")
            detail.stage = "retrieve"
            searchable = published_chunk_query(ctx.user_id, course_id).where(
                MaterialChunkRow.embedding.is_not(None)
            )
            available = bool(await database.scalar(select(searchable.exists())))

        chunks = []
        if available:
            vector = await run_sync(self.embedder.query_vector, question)
            matches = await self.jobs.search_published_chunks(
                ctx, course_id, vector, _EVIDENCE_LIMIT
            )
            chunks = [
                EvidenceChunk(
                    chunk_id=hit.chunk_id, material_id=hit.material_id, page=hit.page, text=hit.text
                )
                for hit in matches.items
            ]
        return QuestionInput(
            schema_version=ctx.schema_version,
            course_id=course_id,
            question=question,
            evidence_chunks=chunks,
            material_available=available,
        )

    async def load_checkpoint(
        self, ctx: JobContext, stage: str, input_hash: str
    ) -> Checkpoint | None:
        if stage != _STAGE:
            return None
        async with self.jobs.sessions.begin() as database:
            await self.jobs.lock_course_question_input(database, ctx)
            row = await database.get(MaterialCheckpointRow, (ctx.job_id, stage, input_hash))
            if row is None or row.completed_at is None:
                return None
            return Checkpoint(
                stage=_STAGE,
                input_hash=input_hash,
                payload_ref=input_hash,
                completed_at=row.completed_at.replace(microsecond=0),
                generation=row.generation,
            )

    async def store_stage_payload(
        self, ctx: JobContext, stage: JobStage, input_hash: str, payload: StagePayload
    ) -> str:
        if stage != _STAGE or not isinstance(payload, QuestionOutput):
            raise ContractError("INTERNAL_ERROR", "答疑检查点载荷与阶段不符。")
        async with self.jobs.sessions.begin() as database:
            await self.jobs.lock_course_question_input(database, ctx)
            values = {"generation": ctx.generation, "payload": payload.model_dump(mode="json")}
            await database.execute(
                insert(MaterialCheckpointRow)
                .values(job_id=ctx.job_id, stage=stage, input_hash=input_hash, **values)
                .on_conflict_do_update(
                    index_elements=["job_id", "stage", "input_hash"],
                    set_={**values, "completed_at": None},
                )
            )
        return input_hash

    async def save_checkpoint(self, ctx: JobContext, checkpoint: Checkpoint) -> None:
        async with self.jobs.sessions.begin() as database:
            _, detail, _ = await self.jobs.lock_course_question_input(database, ctx)
            row = await database.get(
                MaterialCheckpointRow, (ctx.job_id, checkpoint.stage, checkpoint.input_hash)
            )
            if (
                checkpoint.stage != _STAGE
                or row is None
                or checkpoint.generation != ctx.generation
                or row.generation != ctx.generation
                or checkpoint.payload_ref != row.input_hash
            ):
                raise ContractError("INPUT_CHANGED", "答疑检查点已变化。")
            row.completed_at = checkpoint.completed_at
            detail.stage = "validate_sources"

    async def load_stage_payload(
        self, ctx: JobContext, checkpoint: Checkpoint
    ) -> QuestionOutput | None:
        if checkpoint.stage != _STAGE or checkpoint.payload_ref != checkpoint.input_hash:
            return None
        async with self.jobs.sessions.begin() as database:
            _, detail, _ = await self.jobs.lock_course_question_input(database, ctx)
            row = await database.get(
                MaterialCheckpointRow, (ctx.job_id, _STAGE, checkpoint.input_hash)
            )
            if row is None or row.completed_at is None or row.generation != checkpoint.generation:
                return None
            try:
                output = QuestionOutput.model_validate(row.payload)
            except ValidationError:
                return None
            detail.stage = "validate_sources"
            return output

    async def publish_question_result(
        self, ctx: JobContext, input: QuestionInput, output: QuestionOutput
    ) -> CourseQuestionResult:
        validate_answer(input, output)
        async with self.jobs.sessions.begin() as database:
            user = await database.get(UserRow, ctx.user_id, with_for_update=True)
            if user is None:
                raise ContractError("INPUT_CHANGED", "无法复核答疑发布资格。")
            slot = await self.jobs._slot(database, ctx.job_id)
            if slot is None:
                prior = await database.scalar(
                    select(CourseQuestionRow)
                    .join(CourseRow, CourseRow.id == CourseQuestionRow.course_id)
                    .where(
                        CourseQuestionRow.job_id == ctx.job_id,
                        CourseRow.user_id == user.id,
                        CourseRow.deleted_at.is_(None),
                    )
                )
                job = await database.get(JobRow, ctx.job_id)
                if (
                    prior is not None
                    and prior.published_at is not None
                    and [prior.course_id] == ctx.allowed_course_ids
                    and (prior.course_id, prior.question) == (input.course_id, input.question)
                    and job is not None
                    and job.kind == ctx.kind == "course_question"
                    and job.status == "succeeded"
                    and job.generation == ctx.generation
                    and job.consent_id == ctx.consent_id
                ):
                    return CourseQuestionResult(type="course_question", question_id=prior.id)
                raise ContractError("INPUT_CHANGED", "无法复核答疑发布资格。")
            job, detail, course = await self.jobs.lock_course_question_input(database, ctx)
            if (course.id, detail.question) != (input.course_id, input.question):
                raise ContractError("INPUT_CHANGED", "答复与原问题不一致。")

            sources = {}
            evidence_ids = {chunk.chunk_id for chunk in input.evidence_chunks}
            if evidence_ids:
                rows = await database.execute(
                    course_question_sources(ctx.user_id, course.id, evidence_ids)
                    .join(JobToolEvidenceRow, JobToolEvidenceRow.chunk_id == MaterialChunkRow.id)
                    .where(
                        JobToolEvidenceRow.job_id == job.id,
                        JobToolEvidenceRow.generation == ctx.generation,
                    )
                )
                sources = {
                    row.id: SourceRef(
                        chunk_id=row.id,
                        material_id=row.material_id,
                        file_name=row.file_name,
                        page=row.page,
                        valid=True,
                    )
                    for row in rows
                }
                if sources.keys() != evidence_ids:
                    raise ContractError("INVALID_SOURCE", "用于答疑的资料已失效。")

            parts = []
            for part in output.answer_parts:
                verified = sanitize_highlights(part.text, part.highlights)
                extra = {"highlights": verified} if verified else {}
                if part.type == "course_evidence":
                    parts.append(
                        CourseEvidenceAnswer(
                            type="course_evidence",
                            text=part.text,
                            sources=[sources[chunk_id] for chunk_id in part.source_chunk_ids],
                            **extra,
                        )
                    )
                else:
                    parts.append(
                        GeneralExplanationAnswer(
                            type="general_explanation",
                            text=part.text,
                            sources=[],
                            **extra,
                        )
                    )
            detail.answer = {
                "answerParts": [part.model_dump(mode="json") for part in parts],
                "limitations": output.limitations,
            }
            now = await database.scalar(select(func.clock_timestamp()))
            detail.published_at = now.astimezone(UTC).replace(microsecond=0)
            detail.stage = "publish"
            await database.execute(
                delete(MaterialCheckpointRow).where(MaterialCheckpointRow.job_id == job.id)
            )
            self.jobs.publish_success(job, slot)
            return CourseQuestionResult(type="course_question", question_id=detail.id)
