from sqlalchemy import CheckConstraint, String, Text, UniqueConstraint, Uuid, text
from sqlalchemy.orm import Mapped, mapped_column

from app.infrastructure.db.session import Base

USERNAME_UNIQUE_CONSTRAINT = "uq_users_username"


class UserRow(Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("username = lower(username)", name="ck_users_username_lowercase"),
        UniqueConstraint("username", name=USERNAME_UNIQUE_CONSTRAINT),
    )

    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True)
    username: Mapped[str] = mapped_column(String(32))
    nickname: Mapped[str] = mapped_column(String(50))
    password_hash: Mapped[str] = mapped_column(Text)
    revision: Mapped[int] = mapped_column(server_default=text("1"))
    input_revision: Mapped[int] = mapped_column(server_default=text("1"))
