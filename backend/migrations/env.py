import asyncio

from alembic import context

from app.config import Settings
from app.infrastructure.db.models import (  # noqa: F401
    assessment,
    availability,
    course,
    course_question,
    idempotency,
    job,
    material,
    material_note,
    material_result,
    model_consent,
    plan,
    preferences,
    session,
)
from app.infrastructure.db.session import Base, configure_event_loop, create_database_engine

target_metadata = Base.metadata


def run_offline() -> None:
    context.configure(
        url=str(Settings().database_url), target_metadata=target_metadata, literal_binds=True
    )
    with context.begin_transaction():
        context.run_migrations()


def apply_migrations(connection) -> None:
    context.configure(connection=connection, target_metadata=target_metadata, compare_type=True)
    with context.begin_transaction():
        context.run_migrations()


async def run_online() -> None:
    engine = create_database_engine(Settings())
    try:
        async with engine.connect() as connection:
            await connection.run_sync(apply_migrations)
    finally:
        await engine.dispose()


if context.is_offline_mode():
    run_offline()
else:
    configure_event_loop()
    asyncio.run(run_online())
