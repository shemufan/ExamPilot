from app.application.errors import ContractError
from app.application.ports.course_questions import CourseQuestionRepository
from app.application.schemas.api.generated import CourseQuestion, CourseQuestionRequest, JobReceipt


class CourseQuestionService:
    def __init__(self, repository: CourseQuestionRepository) -> None:
        self.repository = repository

    async def create(
        self, token_hash: bytes, csrf: str | None, course_id: str, payload: CourseQuestionRequest
    ) -> JobReceipt:
        if not payload.question.strip() or "\x00" in payload.question:
            raise ContractError("INVALID_INPUT", "请输入有效的问题。")
        if "\x00" in payload.idempotency_key:
            raise ContractError("INVALID_INPUT", "幂等键包含不支持的字符。")
        return await self.repository.create(token_hash, csrf, course_id, payload)

    async def get(self, token_hash: bytes, question_id: str) -> CourseQuestion:
        return await self.repository.get(token_hash, question_id)
