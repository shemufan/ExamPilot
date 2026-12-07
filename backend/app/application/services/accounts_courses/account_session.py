from app.application.errors import ContractError
from app.application.ports.sessions import AccountPasswords, AccountSessionRepository
from app.application.schemas.api.generated import (
    CurrentUserResponse,
    PasswordChangeRequest,
    User,
    UserPatchRequest,
)


class AccountSessionService:
    def __init__(self, sessions: AccountSessionRepository, passwords: AccountPasswords) -> None:
        self.sessions = sessions
        self.passwords = passwords

    async def logout(self, token_hash: bytes, csrf_token: str | None) -> None:
        await self.sessions.revoke_session(token_hash, csrf_token)

    async def get_current_user(self, token_hash: bytes) -> CurrentUserResponse:
        return await self.sessions.get_current_user(token_hash)

    async def update_nickname(
        self, token_hash: bytes, csrf_token: str | None, payload: UserPatchRequest
    ) -> User:
        nickname = payload.nickname if isinstance(payload.nickname, str) else None
        if nickname is not None and "\x00" in nickname:
            raise ContractError(
                "INVALID_INPUT", "昵称包含不支持的字符。", details={"field": "nickname"}
            )
        return await self.sessions.update_nickname(
            token_hash, csrf_token, payload.revision, nickname
        )

    async def change_password(
        self, token_hash: bytes, csrf_token: str | None, payload: PasswordChangeRequest
    ) -> None:
        password_hash = await self.sessions.get_password_hash(token_hash, csrf_token)
        if payload.new_password != payload.confirm_password:
            raise ContractError(
                "INVALID_INPUT", "两次输入的新密码不一致。", details={"field": "confirmPassword"}
            )
        if not await self.passwords.verify(payload.current_password, password_hash):
            raise ContractError("INVALID_CREDENTIALS", "当前密码错误。")

        new_password_hash = await self.passwords.hash(payload.new_password)
        await self.sessions.change_password(
            token_hash, csrf_token, password_hash, new_password_hash
        )
