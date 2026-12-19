import json
from hashlib import sha256

from app.application.errors import ContractError
from app.application.ports.model_consents import ModelConsentRepository
from app.application.schemas.api.generated import ConsentCreateRequest, ConsentList, ModelConsent
from app.domain.consent_scope import CATEGORIES
from app.domain.contract_types import ConsentPurpose, ConsentStatus


class ModelConsentService:
    def __init__(self, repository: ModelConsentRepository) -> None:
        self.repository = repository

    async def create(
        self, token_hash: bytes, csrf_token: str | None, payload: ConsentCreateRequest
    ) -> ModelConsent:
        if payload.purpose == "ai_learning_v1":
            if payload.course_ids or payload.expires_in_seconds != -1:
                raise ContractError(
                    "INVALID_INPUT", "全局授权需要明确选择长期有效且不指定单门课程。"
                )
        elif bool(payload.course_ids) == (payload.expires_in_seconds == -1):
            raise ContractError("INVALID_INPUT", "单独授权需要选择课程并指定有效时长。")
        elif payload.purpose != "plan_generation" and len(payload.course_ids) > 1:
            raise ContractError(
                "INVALID_INPUT", "该授权用途只能选择一门课程。", details={"field": "courseIds"}
            )
        categories = CATEGORIES[payload.purpose]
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

    async def revoke(
        self,
        token_hash: bytes,
        csrf_token: str | None,
        consent_id: str,
        purpose: ConsentPurpose | None = None,
    ) -> None:
        if purpose == "ai_learning_v1":
            raise ContractError("INVALID_INPUT", "请指定要撤销的单项功能。")
        await self.repository.revoke_consent(token_hash, csrf_token, consent_id, purpose)
