from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker

from app.application.services.health import HealthService
from app.config import Settings
from app.infrastructure.db.session import (
    PostgresProbe,
    create_database_engine,
    create_session_factory,
)


@dataclass
class Runtime:
    settings: Settings
    engine: AsyncEngine
    sessions: async_sessionmaker
    health: HealthService

    async def close(self) -> None:
        await self.engine.dispose()


def build_runtime(settings: Settings | None = None) -> Runtime:
    config = settings or Settings()
    engine = create_database_engine(config)
    return Runtime(
        settings=config,
        engine=engine,
        sessions=create_session_factory(engine),
        health=HealthService(PostgresProbe(engine, config.database_connect_timeout_seconds)),
    )
