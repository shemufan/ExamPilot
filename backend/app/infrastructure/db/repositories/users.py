from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import InterfaceError, OperationalError
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.application.errors import ContractError
from app.application.schemas.api.generated import User
from app.infrastructure.db.models.user import USERNAME_UNIQUE_CONSTRAINT, UserRow


class PostgresUserRepository:
    def __init__(self, sessions: async_sessionmaker) -> None:
        self.sessions = sessions

    async def create(self, user: User, password_hash: str) -> bool:
        statement = (
            insert(UserRow)
            .values(
                id=user.id,
                username=user.username,
                nickname=user.nickname,
                password_hash=password_hash,
                revision=user.revision,
            )
            .on_conflict_do_nothing(constraint=USERNAME_UNIQUE_CONSTRAINT)
            .returning(UserRow.id)
        )
        try:
            async with self.sessions.begin() as session:
                created_id = await session.scalar(statement)
        except (InterfaceError, OperationalError):
            raise ContractError("SERVICE_UNAVAILABLE", "数据库暂不可用。", True) from None
        return created_id is not None
