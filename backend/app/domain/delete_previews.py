import json
from base64 import urlsafe_b64decode, urlsafe_b64encode
from binascii import Error as Base64Error
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from hashlib import sha256
from hmac import compare_digest, digest
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.domain.contract_types import Identifier, Revision, Timestamp

DELETE_PREVIEW_TTL = timedelta(minutes=10)
DELETE_PREVIEW_KEY_BYTES = 32
DELETE_PREVIEW_MAX_TOKEN_LENGTH = 2000


@dataclass(frozen=True)
class DeleteImpact:
    material_ids: tuple[str, ...] = ()
    knowledge_point_ids: tuple[str, ...] = ()
    assessment_ids: tuple[str, ...] = ()
    submission_ids: tuple[str, ...] = ()
    affected_task_keys: tuple[str, ...] = ()
    note_ids: tuple[str, ...] = ()
    removed_point_ids: tuple[str, ...] = ()
    point_revisions: tuple[str, ...] = ()

    def fingerprint(self) -> str:
        ids = {field: sorted(values) for field, values in asdict(self).items()}
        if not self.note_ids:
            # Keep existing preview signatures usable when there are no affected notes.
            ids.pop("note_ids")
        if not self.removed_point_ids:
            ids.pop("removed_point_ids")
        if not self.point_revisions:
            ids.pop("point_revisions")
        encoded = json.dumps(ids, sort_keys=True, separators=(",", ":")).encode("utf-8")
        return sha256(encoded).hexdigest()


class DeletePreviewClaims(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", frozen=True)

    user_id: Identifier
    resource_type: Literal["course", "material", "submission"]
    resource_id: Identifier
    revision: Revision
    impact_hash: Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]
    expires_at: Timestamp


class DeletePreviewSigner:
    def __init__(self, key: bytes) -> None:
        self._key = key

    def _signature(self, payload: str) -> str:
        signature = digest(self._key, payload.encode("ascii"), "sha256")
        return urlsafe_b64encode(signature).rstrip(b"=").decode("ascii")

    def sign(self, claims: DeletePreviewClaims) -> str:
        payload = urlsafe_b64encode(claims.model_dump_json().encode("utf-8"))
        encoded = payload.rstrip(b"=").decode("ascii")
        return f"{encoded}.{self._signature(encoded)}"

    def verify(self, token: str, now: datetime) -> DeletePreviewClaims | None:
        if len(token) > DELETE_PREVIEW_MAX_TOKEN_LENGTH or not token.isascii():
            return None
        payload, separator, signature = token.partition(".")
        if not separator or not compare_digest(signature, self._signature(payload)):
            return None
        try:
            decoded = urlsafe_b64decode(payload + "=" * (-len(payload) % 4))
            claims = DeletePreviewClaims.model_validate_json(decoded)
        except (Base64Error, ValidationError):
            return None
        return claims if now < claims.expires_at else None
