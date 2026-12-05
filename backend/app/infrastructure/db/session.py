import asyncio
import logging
import sys

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

from app.application.errors import ContractError
from app.config import Settings

logger = logging.getLogger(__name__)


class Base(DeclarativeBase):
    pass


def configure_event_loop() -> None:
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())


def create_event_loop() -> asyncio.AbstractEventLoop:
    """Select a psycopg-compatible loop before Uvicorn creates the running loop."""
    return asyncio.SelectorEventLoop()


def create_database_engine(settings: Settings) -> AsyncEngine:
    return create_async_engine(
        str(settings.database_url),
        pool_pre_ping=True,
        connect_args={"connect_timeout": settings.database_connect_timeout_seconds},
        hide_parameters=True,
    )


def create_session_factory(engine: AsyncEngine) -> async_sessionmaker:
    return async_sessionmaker(engine, expire_on_commit=False)


class PostgresProbe:
    def __init__(self, engine: AsyncEngine, timeout_seconds: int) -> None:
        self.engine = engine
        self.timeout_seconds = timeout_seconds

    async def check(self) -> None:
        try:
            async with asyncio.timeout(self.timeout_seconds):
                async with self.engine.connect() as connection:
                    await connection.execute(text("SELECT 1"))
                    extension = await connection.scalar(
                        text("SELECT extversion FROM pg_extension WHERE extname = 'vector'")
                    )
                    if extension is None:
                        raise ContractError(
                            "SERVICE_UNAVAILABLE", "pgvector 尚未初始化，请运行迁移。", True
                        )
        except (SQLAlchemyError, TimeoutError, OSError) as error:
            logger.warning("database_probe_failed error_type=%s", type(error).__name__)
            raise ContractError("SERVICE_UNAVAILABLE", "数据库暂不可用。", True) from None
