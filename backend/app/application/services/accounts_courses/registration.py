from uuid import uuid4

from app.application.errors import ContractError
from app.application.ports.accounts import PasswordHasher, UserRepository
from app.application.schemas.api.generated import RegisterRequest, User


class RegistrationService:
    def __init__(self, users: UserRepository, passwords: PasswordHasher) -> None:
        self.users = users
        self.passwords = passwords

    async def register(self, payload: RegisterRequest) -> User:
        if payload.password != payload.confirm_password:
            raise ContractError(
                "INVALID_INPUT", "两次输入的密码不一致。", details={"field": "confirmPassword"}
            )
        if "\x00" in payload.nickname:
            raise ContractError(
                "INVALID_INPUT", "昵称包含不支持的字符。", details={"field": "nickname"}
            )

        user = User(
            id=str(uuid4()),
            username=payload.username.lower(),
            nickname=payload.nickname,
            revision=1,
        )
        password_hash = await self.passwords.hash(payload.password)
        if not await self.users.create(user, password_hash):
            raise ContractError("USERNAME_TAKEN", "用户名已被使用。", details={"field": "username"})
        return user
