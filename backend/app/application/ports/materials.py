from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import BinaryIO, Protocol

from app.application.schemas.api.generated import (
    DeleteCounts,
    DeleteResponse,
    JobReceipt,
    KnowledgeCreateRequest,
    KnowledgeMutationResponse,
    KnowledgePatchRequest,
    KnowledgePoint,
    KnowledgePointList,
    MaterialList,
    MaterialPagesResponse,
    ReprocessRequest,
    SourceRef,
    UploadReceipt,
)
from app.domain.delete_previews import DeleteImpact

MAX_PDF_BYTES = 20 * 1024 * 1024
MAX_PDF_PAGES = 50
MAX_UPLOAD_FILES = 5


@dataclass(frozen=True)
class UploadedPdf:
    file_name: str
    content_type: str | None
    stream: BinaryIO


@dataclass(frozen=True)
class StagedPdf:
    id: str
    file_name: str
    size_bytes: int
    page_count: int
    sha256: bytes


@dataclass(frozen=True)
class MaterialFile:
    material_id: str
    file_name: str
    size_bytes: int


@dataclass(frozen=True)
class MaterialSearchChunk:
    source: SourceRef
    text: str
    cosine_score: float | None


class MaterialQueryEmbedding(Protocol):
    def query_vector(self, query: str) -> list[float]: ...


@dataclass(frozen=True)
class MaterialDeleteSnapshot:
    user_id: str
    material_id: str
    revision: int
    now: datetime
    impact: DeleteImpact

    def counts(self) -> DeleteCounts:
        return DeleteCounts(
            materials=len(self.impact.material_ids),
            knowledge_points=len(self.impact.knowledge_point_ids),
            assessments=len(self.impact.assessment_ids),
            submissions=len(self.impact.submission_ids),
            affected_tasks=len(self.impact.affected_task_keys),
        )


class MaterialFileStore(Protocol):
    def path(self, material_id: str) -> Path: ...
    async def stage(self, upload: UploadedPdf) -> StagedPdf: ...
    async def discard_staged(self, material_id: str) -> None: ...


class MaterialRepository(Protocol):
    async def authorize_upload(
        self, token_hash: bytes, csrf_token: str | None, course_id: str
    ) -> None: ...

    async def register_upload(
        self,
        token_hash: bytes,
        csrf_token: str | None,
        course_id: str,
        consent_id: str,
        idempotency_key: str,
        request_hash: bytes,
        files: Sequence[StagedPdf],
    ) -> UploadReceipt: ...

    async def list_materials(self, token_hash: bytes, course_id: str) -> MaterialList: ...

    async def list_knowledge_points(
        self, token_hash: bytes, course_id: str, included: bool | None
    ) -> KnowledgePointList: ...

    async def create_knowledge_point(
        self,
        token_hash: bytes,
        csrf: str | None,
        course_id: str,
        request: KnowledgeCreateRequest,
        request_hash: bytes,
    ) -> KnowledgePoint: ...

    async def delete_knowledge_point(
        self, token_hash: bytes, csrf: str | None, point_id: str, revision: int
    ) -> None: ...

    async def update_knowledge_point(
        self, token_hash: bytes, csrf: str | None, point_id: str, request: KnowledgePatchRequest
    ) -> KnowledgeMutationResponse: ...

    async def get_file(self, token_hash: bytes, material_id: str) -> MaterialFile: ...

    async def get_pages(
        self, token_hash: bytes, material_id: str, first: int, last: int
    ) -> MaterialPagesResponse: ...

    async def get_source(self, token_hash: bytes, chunk_id: str) -> SourceRef: ...

    async def has_searchable_chunks(
        self, token_hash: bytes, csrf_token: str | None, course_id: str
    ) -> bool: ...

    async def search_chunks(
        self, token_hash: bytes, csrf_token: str | None, course_id: str, vector: list[float]
    ) -> list[MaterialSearchChunk]: ...

    async def reprocess(
        self,
        token_hash: bytes,
        csrf: str | None,
        material_id: str,
        request: ReprocessRequest,
        request_hash: bytes,
    ) -> JobReceipt: ...

    async def delete_snapshot(
        self, token_hash: bytes, material_id: str
    ) -> MaterialDeleteSnapshot: ...

    async def delete_material(
        self,
        token_hash: bytes,
        csrf: str | None,
        material_id: str,
        delete_token: str,
        idempotency_key: str,
        request_hash: bytes,
    ) -> DeleteResponse: ...
