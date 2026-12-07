from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker

from app.application.services.accounts_courses.account_session import AccountSessionService
from app.application.services.accounts_courses.course_creation import CourseCreationService
from app.application.services.accounts_courses.course_detail import CourseDetailService
from app.application.services.accounts_courses.course_listing import CourseListingService
from app.application.services.accounts_courses.course_update import CourseUpdateService
from app.application.services.accounts_courses.login import LoginService
from app.application.services.accounts_courses.registration import RegistrationService
from app.application.services.health import HealthService
from app.config import Settings
from app.infrastructure.db.repositories.account_sessions import PostgresAccountSessionRepository
from app.infrastructure.db.repositories.courses import PostgresCourseRepository
from app.infrastructure.db.repositories.sessions import PostgresSessionRepository
from app.infrastructure.db.repositories.users import PostgresUserRepository
from app.infrastructure.db.session import (
    PostgresProbe,
    create_database_engine,
    create_session_factory,
)
from app.infrastructure.passwords import Argon2PasswordHasher


@dataclass
class Runtime:
    settings: Settings
    engine: AsyncEngine
    sessions: async_sessionmaker
    health: HealthService
    registration: RegistrationService
    login: LoginService
    account_session: AccountSessionService
    course_creation: CourseCreationService
    course_detail: CourseDetailService
    course_listing: CourseListingService
    course_update: CourseUpdateService

    async def close(self) -> None:
        await self.engine.dispose()


def build_runtime(settings: Settings | None = None) -> Runtime:
    config = settings or Settings()
    engine = create_database_engine(config)
    sessions = create_session_factory(engine)
    users = PostgresUserRepository(sessions)
    courses = PostgresCourseRepository(sessions)
    passwords = Argon2PasswordHasher()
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
        course_creation=CourseCreationService(courses),
        course_detail=CourseDetailService(courses),
        course_listing=CourseListingService(courses),
        course_update=CourseUpdateService(courses),
    )
