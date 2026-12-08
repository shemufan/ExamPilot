import json
from hashlib import sha256

from app.application.errors import ContractError
from app.application.ports.model_consents import ModelConsentRepository
from app.application.schemas.api.generated import ConsentCreateRequest, ConsentList, ModelConsent
from app.domain.contract_types import ConsentPurpose, ConsentStatus, DataCategory

_DATA_CATEGORIES: dict[ConsentPurpose, tuple[DataCategory, ...]] = {
    "material_processing": ("course_text", "source_metadata"),
    "assessment_generation": ("course_text", "source_metadata", "knowledge_summary"),
    "plan_generation": (
        "knowledge_summary",
        "mastery_summary",
        "exam_schedule",
        "availability",
        "task_progress",
    ),
    "course_question": ("course_text", "source_metadata", "user_question"),
}


class ModelConsentService:
    def __init__(self, repository: ModelConsentRepository) -> None:
        self.repository = repository

    async def create(
        self, token_hash: bytes, csrf_token: str | None, payload: ConsentCreateRequest
    ) -> ModelConsent:
        if payload.purpose != "plan_generation" and len(payload.course_ids) != 1:
            raise ContractError(
                "INVALID_INPUT", "该授权用途只能选择一门课程。", details={"field": "courseIds"}
            )
        categories = _DATA_CATEGORIES[payload.purpose]
        if set(payload.data_categories) != set(categories):
            raise ContractError(
                "INVALID_INPUT",
                "数据类别与授权用途不匹配。",
                details={"field": "dataCategories"},
            )
        if "\x00" in payload.idempotency_key:
            raise ContractError(
                "INVALID_INPUT", "幂等键包含不支持的字符。", details={"field": "idempotencyKey"}
            )

        normalized = payload.model_copy(
            update={"course_ids": sorted(payload.course_ids), "data_categories": list(categories)}
        )
        canonical_body = json.dumps(
            normalized.model_dump(mode="json", exclude={"idempotency_key"}),
            sort_keys=True,
            separators=(",", ":"),
        )
        request_hash = sha256(canonical_body.encode("utf-8")).digest()
        return await self.repository.create_consent(
            token_hash, csrf_token, normalized, request_hash
        )

    async def list(
        self, token_hash: bytes, status: ConsentStatus | None, limit: int, offset: int
    ) -> ConsentList:
        return await self.repository.list_consents(token_hash, status, limit, offset)

    async def revoke(self, token_hash: bytes, csrf_token: str | None, consent_id: str) -> None:
        await self.repository.revoke_consent(token_hash, csrf_token, consent_id)
