from app.application.errors import ContractError
from app.application.ports.course_questions import CourseQuestionRepository
from app.application.schemas.api.generated import CourseQuestion, CourseQuestionRequest, JobReceipt
from app.domain.answer_text import strip_internal_chunk_ids


def _sanitize_course_question(question: CourseQuestion) -> CourseQuestion:
    ids = {source.chunk_id for part in question.answer_parts for source in part.sources}
    if not ids:
        return question
    parts = []
    for part in question.answer_parts:
        text = strip_internal_chunk_ids(part.text, ids) or "请查看下方来源资料。"
        updates: dict[str, object] = {"text": text}
        highlights = getattr(part, "highlights", None)
        if isinstance(highlights, list):
            cleaned = [
                strip_internal_chunk_ids(item, ids) for item in highlights if isinstance(item, str)
            ]
            updates["highlights"] = [item for item in cleaned if item and item in text]
        parts.append(part.model_copy(update=updates))
    limitations = [
        cleaned for item in question.limitations if (cleaned := strip_internal_chunk_ids(item, ids))
    ]
    return question.model_copy(update={"answer_parts": parts, "limitations": limitations})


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
        return _sanitize_course_question(await self.repository.get(token_hash, question_id))
