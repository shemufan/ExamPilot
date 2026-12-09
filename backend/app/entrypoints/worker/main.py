import argparse
import asyncio
import logging
import signal
from uuid import uuid4

import httpx
from sqlalchemy.exc import InterfaceError, OperationalError

from app.bootstrap import build_runtime
from app.entrypoints.worker.assessments import execute_assessment_job
from app.entrypoints.worker.course_questions import execute_course_question_job
from app.entrypoints.worker.materials import execute_material_job
from app.entrypoints.worker.plans import execute_plan_job
from app.infrastructure.db.repositories.assessment_processing import PostgresAssessmentProcessing
from app.infrastructure.db.repositories.course_question_processing import (
    PostgresCourseQuestionProcessing,
)
from app.infrastructure.db.repositories.material_jobs import PostgresMaterialJobs
from app.infrastructure.db.repositories.material_processing import PostgresMaterialProcessing
from app.infrastructure.db.repositories.plan_data import PLAN_JOB_KINDS
from app.infrastructure.db.repositories.plan_processing import PostgresPlanProcessing
from app.infrastructure.db.session import configure_event_loop
from app.infrastructure.material_model import MaterialModel
from app.infrastructure.storage.material_embedding import LocalMaterialEmbedding
from app.logging import configure_logging

logger = logging.getLogger(__name__)


async def run_worker(stop: asyncio.Event, check_only: bool = False) -> None:
    runtime = build_runtime()
    configure_logging(runtime.settings.log_level)
    logger.info(
        "worker_started queue=postgresql "
        "mode=material_processing,assessment_generation,plan_generation,replan,course_question"
    )
    try:
        if check_only or stop.is_set():
            return
        jobs = PostgresMaterialJobs(runtime.sessions)
        materials = runtime.material_repository
        embedder = LocalMaterialEmbedding(runtime.settings.embedding_model_path)
        processing = PostgresMaterialProcessing(jobs, materials.files, embedder)
        assessments = PostgresAssessmentProcessing(jobs, embedder)
        questions = PostgresCourseQuestionProcessing(jobs, embedder)
        plans = PostgresPlanProcessing(jobs)
        owner = str(uuid4())
        tasks: set[asyncio.Task] = set()
        async with httpx.AsyncClient(follow_redirects=False) as client:
            model = MaterialModel(runtime.settings, jobs, client)
            try:
                while not stop.is_set():
                    for task in {task for task in tasks if task.done()}:
                        tasks.remove(task)
                        if not task.cancelled() and (error := task.exception()) is not None:
                            logger.error("job_failed_to_finish error_type=%s", type(error).__name__)
                    try:
                        await materials.cleanup_deleted()
                        while (
                            len(tasks) < runtime.settings.ai_max_concurrency and not stop.is_set()
                        ):
                            ctx = await jobs.claim(owner)
                            if ctx is None:
                                break
                            if ctx.kind == "assessment_generation":
                                invocation = execute_assessment_job(jobs, ctx, assessments, model)
                            elif ctx.kind == "course_question":
                                invocation = execute_course_question_job(
                                    jobs, ctx, questions, model
                                )
                            elif ctx.kind in PLAN_JOB_KINDS:
                                invocation = execute_plan_job(jobs, ctx, plans, model, embedder)
                            else:
                                invocation = execute_material_job(jobs, ctx, processing, model)
                            tasks.add(asyncio.create_task(invocation))
                    except (InterfaceError, OperationalError) as error:
                        logger.warning(
                            "worker_queue_unavailable error_type=%s", type(error).__name__
                        )
                    try:
                        await asyncio.wait_for(stop.wait(), timeout=1)
                    except TimeoutError:
                        pass
            finally:
                for task in tasks:
                    task.cancel()
                await asyncio.gather(*tasks, return_exceptions=True)
    finally:
        await runtime.close()
        logger.info("worker_stopped")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="ExamPilot Worker for material, assessment, planning and course question jobs."
    )
    parser.add_argument("--check", action="store_true", help="Validate bootstrap then exit.")
    options = parser.parse_args()
    configure_event_loop()

    async def serve() -> None:
        stop = asyncio.Event()
        loop = asyncio.get_running_loop()
        previous_handlers = {}
        for stop_signal in (signal.SIGINT, signal.SIGTERM):
            previous_handlers[stop_signal] = signal.signal(
                stop_signal, lambda *_: loop.call_soon_threadsafe(stop.set)
            )
        try:
            await run_worker(stop, check_only=options.check)
        finally:
            for stop_signal, previous in previous_handlers.items():
                signal.signal(stop_signal, previous)

    asyncio.run(serve())


if __name__ == "__main__":
    main()
