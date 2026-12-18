from dataclasses import dataclass
from secrets import token_bytes

from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker

from app.application.services.accounts_courses.account_session import AccountSessionService
from app.application.services.accounts_courses.availability_read import AvailabilityReadService
from app.application.services.accounts_courses.availability_write import AvailabilityWriteService
from app.application.services.accounts_courses.course_creation import CourseCreationService
from app.application.services.accounts_courses.course_delete import CourseDeleteService
from app.application.services.accounts_courses.course_delete_preview import (
    CourseDeletePreviewService,
)
from app.application.services.accounts_courses.course_detail import CourseDetailService
from app.application.services.accounts_courses.course_listing import CourseListingService
from app.application.services.accounts_courses.course_update import CourseUpdateService
from app.application.services.accounts_courses.login import LoginService
from app.application.services.accounts_courses.preferences import PreferencesService
from app.application.services.accounts_courses.registration import RegistrationService
from app.application.services.assessments_mastery.assessments import AssessmentService
from app.application.services.health import HealthService
from app.application.services.jobs import JobService
from app.application.services.materials_knowledge.course_questions import CourseQuestionService
from app.application.services.materials_knowledge.material_notes import MaterialNoteService
from app.application.services.materials_knowledge.materials import MaterialService
from app.application.services.model_consents import ModelConsentService
from app.application.services.overview import OverviewService
from app.application.services.plans_execution.plans import PlanService
from app.config import Settings
from app.domain.delete_previews import DELETE_PREVIEW_KEY_BYTES, DeletePreviewSigner
from app.infrastructure.db.repositories.account_sessions import PostgresAccountSessionRepository
from app.infrastructure.db.repositories.assessments import PostgresAssessments
from app.infrastructure.db.repositories.availability import PostgresAvailabilityRepository
from app.infrastructure.db.repositories.course_questions import PostgresCourseQuestions
from app.infrastructure.db.repositories.courses import PostgresCourseRepository
from app.infrastructure.db.repositories.jobs import PostgresJobs
from app.infrastructure.db.repositories.material_notes import PostgresMaterialNotes
from app.infrastructure.db.repositories.materials import PostgresMaterials
from app.infrastructure.db.repositories.model_consents import PostgresModelConsentRepository
from app.infrastructure.db.repositories.overview import PostgresOverview
from app.infrastructure.db.repositories.plans import PostgresPlans
from app.infrastructure.db.repositories.preferences import PostgresPreferences
from app.infrastructure.db.repositories.sessions import PostgresSessionRepository
from app.infrastructure.db.repositories.users import PostgresUserRepository
from app.infrastructure.db.session import (
    PostgresProbe,
    create_database_engine,
    create_session_factory,
)
from app.infrastructure.passwords import Argon2PasswordHasher
from app.infrastructure.plan_chat_router import LlmPlanChatRouter
from app.infrastructure.storage.material_embedding import LocalMaterialEmbedding
from app.infrastructure.storage.material_files import PrivateMaterialFiles


@dataclass
class Runtime:
    settings: Settings
    engine: AsyncEngine
    sessions: async_sessionmaker
    health: HealthService
    registration: RegistrationService
    login: LoginService
    account_session: AccountSessionService
    availability_read: AvailabilityReadService
    availability_write: AvailabilityWriteService
    preferences: PreferencesService
    course_creation: CourseCreationService
    course_delete: CourseDeleteService
    course_delete_preview: CourseDeletePreviewService
    course_detail: CourseDetailService
    course_listing: CourseListingService
    course_update: CourseUpdateService
    model_consents: ModelConsentService
    materials: MaterialService
    material_notes: MaterialNoteService
    jobs: JobService
    course_questions: CourseQuestionService
    assessments: AssessmentService
    plans: PlanService
    overview: OverviewService
    material_repository: PostgresMaterials

    async def close(self) -> None:
        await self.engine.dispose()


def build_runtime(settings: Settings | None = None) -> Runtime:
    config = settings or Settings()
    engine = create_database_engine(config)
    sessions = create_session_factory(engine)
    users = PostgresUserRepository(sessions)
    passwords = Argon2PasswordHasher()
    signing_key = config.delete_preview_signing_key.get_secret_value().encode("utf-8")
    if not signing_key and config.app_env != "production":
        signing_key = token_bytes(DELETE_PREVIEW_KEY_BYTES)
    delete_preview_signer = (
        DeletePreviewSigner(signing_key) if len(signing_key) >= DELETE_PREVIEW_KEY_BYTES else None
    )
    courses = PostgresCourseRepository(sessions, delete_preview_signer)
    availability = PostgresAvailabilityRepository(sessions)
    files = PrivateMaterialFiles(config.private_storage_path)
    material_repository = PostgresMaterials(sessions, files, delete_preview_signer)
    return Runtime(
        settings=config,
        engine=engine,
        sessions=sessions,
        health=HealthService(PostgresProbe(engine, config.database_connect_timeout_seconds)),
        registration=RegistrationService(users, passwords),
        login=LoginService(users, passwords, PostgresSessionRepository(sessions)),
        account_session=AccountSessionService(
            PostgresAccountSessionRepository(sessions), passwords
        ),
        availability_read=AvailabilityReadService(availability),
        availability_write=AvailabilityWriteService(availability),
        preferences=PreferencesService(PostgresPreferences(sessions)),
        course_creation=CourseCreationService(courses),
        course_delete=CourseDeleteService(courses),
        course_delete_preview=CourseDeletePreviewService(courses, delete_preview_signer),
        course_detail=CourseDetailService(courses),
        course_listing=CourseListingService(courses),
        course_update=CourseUpdateService(courses),
        model_consents=ModelConsentService(PostgresModelConsentRepository(sessions)),
        materials=MaterialService(
            material_repository,
            files,
            delete_preview_signer,
            LocalMaterialEmbedding(config.embedding_model_path),
        ),
        material_notes=MaterialNoteService(PostgresMaterialNotes(sessions)),
        jobs=JobService(PostgresJobs(sessions)),
        course_questions=CourseQuestionService(PostgresCourseQuestions(sessions)),
        assessments=AssessmentService(PostgresAssessments(sessions, delete_preview_signer)),
        plans=PlanService(PostgresPlans(sessions, LlmPlanChatRouter(config))),
        overview=OverviewService(PostgresOverview(sessions)),
        material_repository=material_repository,
    )
