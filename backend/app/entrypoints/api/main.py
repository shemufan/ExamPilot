import logging
from contextlib import asynccontextmanager
from time import monotonic
from uuid import uuid4

from fastapi import FastAPI, Request

from app.bootstrap import build_runtime
from app.config import Settings
from app.entrypoints.api.errors import error_response, install_exception_handlers
from app.entrypoints.api.routes import (
    assessments,
    availability,
    course_questions,
    courses,
    health,
    jobs,
    material_notes,
    materials,
    model_consents,
    overview,
    plans,
    preferences,
    sessions,
    users,
)
from app.infrastructure.db.session import configure_event_loop
from app.logging import configure_logging

configure_event_loop()
logger = logging.getLogger(__name__)


def create_app(settings: Settings | None = None) -> FastAPI:
    config = settings or Settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        configure_logging(config.log_level)
        runtime = build_runtime(config)
        app.state.runtime = runtime
        try:
            yield
        finally:
            await runtime.close()

    app = FastAPI(
        title="ExamPilot Engineering API",
        version="0.1.0",
        description="ExamPilot accounts, courses, materials, assessments, plans and jobs API.",
        lifespan=lifespan,
        docs_url="/api/docs",
        openapi_url="/api/openapi.json",
        redoc_url=None,
    )
    install_exception_handlers(app)

    @app.middleware("http")
    async def request_context(request: Request, call_next):
        request.state.request_id = str(uuid4())
        started = monotonic()
        try:
            response = await call_next(request)
        except Exception as error:
            logger.error(
                "request_failed request_id=%s error_type=%s",
                request.state.request_id,
                type(error).__name__,
            )
            response = error_response(request, 500, "INTERNAL_ERROR", "服务内部错误。")
        response.headers["X-Request-Id"] = request.state.request_id
        logger.info(
            "request_finished request_id=%s method=%s status=%s elapsed_ms=%.2f",
            request.state.request_id,
            request.method,
            response.status_code,
            (monotonic() - started) * 1000,
        )
        return response

    app.include_router(health.router)
    app.include_router(users.router)
    app.include_router(sessions.router)
    app.include_router(courses.router)
    app.include_router(availability.router)
    app.include_router(preferences.router)
    app.include_router(model_consents.router)
    app.include_router(materials.router)
    app.include_router(material_notes.router)
    app.include_router(course_questions.router)
    app.include_router(jobs.router)
    app.include_router(assessments.router)
    app.include_router(plans.router)
    app.include_router(overview.router)
    return app


app = create_app()
