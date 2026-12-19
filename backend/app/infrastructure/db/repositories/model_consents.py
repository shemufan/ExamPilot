import json
from datetime import UTC, timedelta
from uuid import UUID, uuid4

from sqlalchemy import case, func, select, update
from sqlalchemy.exc import InterfaceError, OperationalError
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.application.errors import ContractError
from app.application.schemas.api.generated import ConsentCreateRequest, ConsentList, ModelConsent
from app.domain.consent_scope import CATEGORIES, V1_PURPOSES
from app.domain.contract_types import ConsentPurpose, ConsentStatus
from app.infrastructure.db.models.course import CourseRow
from app.infrastructure.db.models.idempotency import IdempotencyRow
from app.infrastructure.db.models.job import JobRow
from app.infrastructure.db.models.model_consent import LONG_TERM_EXPIRY, ModelConsentRow
from app.infrastructure.db.repositories.account_sessions import (
    check_csrf,
    lock_account_for_session,
    lock_active_session,
    refresh_idle_expiration,
)


def _is_canonical_uuid(identifier: str) -> bool:
    try:
        return str(UUID(identifier)) == identifier
    except ValueError:
        return False


def _response(row: ModelConsentRow, status: ConsentStatus) -> ModelConsent:
    return ModelConsent(
        id=row.id,
        purpose=row.purpose,
        course_ids=row.course_ids,
        data_categories=row.data_categories,
        created_at=row.created_at.astimezone(UTC),
        expires_at=row.expires_at.astimezone(UTC),
        status=status,
    )


class PostgresModelConsentRepository:
    def __init__(self, sessions: async_sessionmaker) -> None:
        self.sessions = sessions

    async def create_consent(
        self,
        token_hash: bytes,
        csrf_token: str | None,
        payload: ConsentCreateRequest,
        request_hash: bytes,
    ) -> ModelConsent:
        try:
            async with self.sessions.begin() as database:
                # Use the same account lock as course writes and retries from other sessions.
                user = await lock_account_for_session(database, token_hash)
                current_session, now = await lock_active_session(database, token_hash)
                check_csrf(current_session, csrf_token)
                if not all(_is_canonical_uuid(course_id) for course_id in payload.course_ids):
                    raise ContractError("NOT_FOUND", "课程不存在。")
                course_ids = await database.scalars(
                    select(CourseRow.id).where(
                        CourseRow.user_id == user.id,
                        CourseRow.id.in_(payload.course_ids),
                        CourseRow.deleted_at.is_(None),
                    )
                )
                if set(course_ids) != set(payload.course_ids):
                    raise ContractError("NOT_FOUND", "课程不存在。")

                method, path = "POST", "/api/model-consents"
                previous = await database.get(
                    IdempotencyRow, (user.id, method, path, payload.idempotency_key)
                )
                refresh_idle_expiration(current_session, now)
                if previous is not None:
                    if previous.request_hash != request_hash:
                        raise ContractError(
                            "IDEMPOTENCY_CONFLICT", "该幂等键已用于不同的授权请求。"
                        )
                    return ModelConsent.model_validate_json(json.dumps(previous.response_body))

                # Scope and categories are canonicalized by ModelConsentService.
                # The account lock serializes concurrent grants with different keys.
                row = await database.scalar(
                    select(ModelConsentRow)
                    .where(
                        ModelConsentRow.user_id == user.id,
                        ModelConsentRow.purpose == payload.purpose,
                        ModelConsentRow.course_ids == payload.course_ids,
                        ModelConsentRow.data_categories == payload.data_categories,
                        ModelConsentRow.revoked_at.is_(None),
                        ModelConsentRow.expires_at > now,
                    )
                    .order_by(ModelConsentRow.expires_at.desc(), ModelConsentRow.id)
                    .limit(1)
                )
                permanent = payload.expires_in_seconds == -1
                if row is None:
                    created_at = now.astimezone(UTC).replace(microsecond=0)
                    row = ModelConsentRow(
                        id=str(uuid4()),
                        user_id=user.id,
                        purpose=payload.purpose,
                        course_ids=payload.course_ids,
                        data_categories=payload.data_categories,
                        created_at=created_at,
                        expires_at=LONG_TERM_EXPIRY
                        if permanent
                        else (created_at + timedelta(seconds=payload.expires_in_seconds)),
                    )
                    database.add(row)
                response = _response(row, "active")
                database.add(
                    IdempotencyRow(
                        user_id=user.id,
                        method=method,
                        path=path,
                        key=payload.idempotency_key,
                        request_hash=request_hash,
                        status_code=201,
                        response_body=response.model_dump(mode="json"),
                    )
                )
                return response
        except (InterfaceError, OperationalError):
            raise ContractError("SERVICE_UNAVAILABLE", "数据库暂不可用。", True) from None

    async def list_consents(
        self, token_hash: bytes, status: ConsentStatus | None, limit: int, offset: int
    ) -> ConsentList:
        try:
            async with self.sessions.begin() as database:
                # Keep the filtered count and page consistent with concurrent consent writes.
                user = await lock_account_for_session(database, token_hash)
                current_session, now = await lock_active_session(database, token_hash)
                effective_status = case(
                    (ModelConsentRow.revoked_at.is_not(None), "revoked"),
                    (ModelConsentRow.expires_at <= now, "expired"),
                    else_="active",
                )
                conditions = [ModelConsentRow.user_id == user.id]
                if status is not None:
                    conditions.append(effective_status == status)
                total = (
                    await database.execute(
                        select(func.count()).select_from(ModelConsentRow).where(*conditions)
                    )
                ).scalar_one()
                refresh_idle_expiration(current_session, now)
                if offset >= total:
                    return ConsentList(items=[], total=total)

                rows = await database.execute(
                    select(ModelConsentRow, effective_status)
                    .where(*conditions)
                    .order_by(ModelConsentRow.created_at.desc(), ModelConsentRow.id.asc())
                    .limit(limit)
                    .offset(offset)
                )
                return ConsentList(
                    items=[_response(row, row_status) for row, row_status in rows], total=total
                )
        except (InterfaceError, OperationalError):
            raise ContractError("SERVICE_UNAVAILABLE", "数据库暂不可用。", True) from None

    async def revoke_consent(
        self,
        token_hash: bytes,
        csrf_token: str | None,
        consent_id: str,
        purpose: ConsentPurpose | None = None,
    ) -> None:
        try:
            async with self.sessions.begin() as database:
                user = await lock_account_for_session(database, token_hash)
                current_session, now = await lock_active_session(database, token_hash)
                check_csrf(current_session, csrf_token)
                if not _is_canonical_uuid(consent_id):
                    raise ContractError("NOT_FOUND", "模型授权不存在。")
                row = await database.scalar(
                    select(ModelConsentRow).where(
                        ModelConsentRow.user_id == user.id, ModelConsentRow.id == consent_id
                    )
                )
                if row is None:
                    raise ContractError("NOT_FOUND", "模型授权不存在。")
                if purpose is not None and row.purpose not in (purpose, "ai_learning_v1"):
                    raise ContractError("INVALID_INPUT", "授权记录与功能不匹配。")
                if row.revoked_at is None:
                    row.revoked_at = now.astimezone(UTC).replace(microsecond=0)
                    if purpose is not None and row.expires_at > now:
                        # Split a legacy bundle atomically. Keep jobs for other features usable.
                        bundle = (
                            await database.scalar(
                                select(ModelConsentRow).where(
                                    ModelConsentRow.user_id == user.id,
                                    ModelConsentRow.purpose == "ai_learning_v1",
                                    ModelConsentRow.revoked_at.is_(None),
                                    ModelConsentRow.expires_at > now,
                                )
                            )
                            if row.purpose != "ai_learning_v1"
                            else row
                        )
                        if bundle is not None:
                            bundle.revoked_at = row.revoked_at
                            for keep in V1_PURPOSES:
                                if keep == purpose:
                                    continue
                                retained = await database.scalar(
                                    select(ModelConsentRow).where(
                                        ModelConsentRow.user_id == user.id,
                                        ModelConsentRow.purpose == keep,
                                        ModelConsentRow.course_ids == [],
                                        ModelConsentRow.revoked_at.is_(None),
                                        ModelConsentRow.expires_at == LONG_TERM_EXPIRY,
                                    )
                                )
                                if retained is None:
                                    retained = ModelConsentRow(
                                        id=str(uuid4()),
                                        user_id=user.id,
                                        purpose=keep,
                                        course_ids=[],
                                        data_categories=list(CATEGORIES[keep]),
                                        created_at=bundle.created_at,
                                        expires_at=bundle.expires_at,
                                    )
                                    database.add(retained)
                                    await database.flush()
                                kinds = (keep, "replan") if keep == "plan_generation" else (keep,)
                                await database.execute(
                                    update(JobRow)
                                    .where(
                                        JobRow.consent_id == bundle.id,
                                        JobRow.kind.in_(kinds),
                                        JobRow.status.in_(("pending", "running")),
                                    )
                                    .values(consent_id=retained.id)
                                )
                    if row.purpose == "ai_learning_v1" or purpose is not None:
                        # Prevent fallback to any duplicate or course-specific grant.
                        await database.execute(
                            update(ModelConsentRow)
                            .where(
                                ModelConsentRow.user_id == user.id,
                                ModelConsentRow.purpose.in_((purpose,) if purpose else V1_PURPOSES),
                                ModelConsentRow.revoked_at.is_(None),
                                ModelConsentRow.expires_at > now,
                            )
                            .values(revoked_at=row.revoked_at)
                        )
                refresh_idle_expiration(current_session, now)
        except (InterfaceError, OperationalError):
            raise ContractError("SERVICE_UNAVAILABLE", "数据库暂不可用。", True) from None
