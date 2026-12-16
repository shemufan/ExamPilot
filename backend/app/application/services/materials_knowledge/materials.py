import json
from collections.abc import Sequence
from datetime import UTC
from hashlib import sha256
from pathlib import Path

from anyio.to_thread import run_sync

from app.application.errors import ContractError
from app.application.ports.materials import (
    MAX_UPLOAD_FILES,
    MaterialFile,
    MaterialFileStore,
    MaterialQueryEmbedding,
    MaterialRepository,
    StagedPdf,
    UploadedPdf,
)
from app.application.schemas.api.generated import (
    DeletePreview,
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
    SearchHit,
    SearchRequest,
    SearchResponse,
    SourceRef,
    UploadReceipt,
)
from app.domain.delete_previews import DELETE_PREVIEW_TTL, DeletePreviewClaims, DeletePreviewSigner
from app.domain.material_search import rank_material_chunks


class MaterialService:
    def __init__(
        self,
        repository: MaterialRepository,
        files: MaterialFileStore,
        signer: DeletePreviewSigner | None,
        query_embedding: MaterialQueryEmbedding,
    ) -> None:
        self.repository = repository
        self.files = files
        self.signer = signer
        self.query_embedding = query_embedding

    async def upload(
        self,
        token_hash: bytes,
        csrf_token: str | None,
        course_id: str,
        consent_id: str,
        idempotency_key: str,
        uploads: Sequence[UploadedPdf],
    ) -> UploadReceipt:
        if not 1 <= len(uploads) <= MAX_UPLOAD_FILES:
            raise ContractError("LIMIT_EXCEEDED", "每次上传须包含 1 至 5 份 PDF。")
        if "\x00" in idempotency_key:
            raise ContractError("INVALID_INPUT", "幂等键包含不支持的字符。")
        await self.repository.authorize_upload(token_hash, csrf_token, course_id)
        staged: list[StagedPdf] = []
        try:
            for upload in uploads:
                staged.append(await self.files.stage(upload))
            canonical = json.dumps(
                {"consentId": consent_id, "files": [(f.file_name, f.sha256.hex()) for f in staged]},
                ensure_ascii=False,
                separators=(",", ":"),
            )
            return await self.repository.register_upload(
                token_hash,
                csrf_token,
                course_id,
                consent_id,
                idempotency_key,
                sha256(canonical.encode("utf-8")).digest(),
                staged,
            )
        finally:
            for file in staged:
                await self.files.discard_staged(file.id)

    async def list(self, token_hash: bytes, course_id: str) -> MaterialList:
        return await self.repository.list_materials(token_hash, course_id)

    async def list_knowledge_points(
        self, token_hash: bytes, course_id: str, included: bool | None
    ) -> KnowledgePointList:
        return await self.repository.list_knowledge_points(token_hash, course_id, included)

    async def create_knowledge_point(
        self, token_hash: bytes, csrf: str | None, course_id: str, request: KnowledgeCreateRequest
    ) -> KnowledgePoint:
        for value in (request.title, request.chapter, request.description, request.idempotency_key):
            if "\x00" in value:
                raise ContractError("INVALID_INPUT", "知识点字段包含不支持的字符。")
        body = request.model_dump(mode="json", by_alias=False, exclude={"idempotency_key"})
        body["source_chunk_ids"] = sorted(request.source_chunk_ids)
        canonical = json.dumps(body, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        return await self.repository.create_knowledge_point(
            token_hash, csrf, course_id, request, sha256(canonical.encode("utf-8")).digest()
        )

    async def delete_knowledge_point(
        self, token_hash: bytes, csrf: str | None, point_id: str, revision: int
    ) -> None:
        await self.repository.delete_knowledge_point(token_hash, csrf, point_id, revision)

    async def update_knowledge_point(
        self, token_hash: bytes, csrf: str | None, point_id: str, request: KnowledgePatchRequest
    ) -> KnowledgeMutationResponse:
        if any(
            isinstance(value, str) and "\x00" in value
            for value in (request.title, request.chapter, request.description)
        ):
            raise ContractError("INVALID_INPUT", "知识点字段包含不支持的字符。")
        return await self.repository.update_knowledge_point(token_hash, csrf, point_id, request)

    async def content(self, token_hash: bytes, material_id: str) -> tuple[MaterialFile, Path]:
        file = await self.repository.get_file(token_hash, material_id)
        return file, self.files.path(file.material_id)

    async def pages(
        self, token_hash: bytes, material_id: str, first: int, last: int
    ) -> MaterialPagesResponse:
        if last < first or last - first >= 10:
            raise ContractError("INVALID_INPUT", "页码范围无效，一次最多读取 10 页。")
        return await self.repository.get_pages(token_hash, material_id, first, last)

    async def source(self, token_hash: bytes, chunk_id: str) -> SourceRef:
        return await self.repository.get_source(token_hash, chunk_id)

    async def search(
        self, token_hash: bytes, csrf: str | None, course_id: str, request: SearchRequest
    ) -> SearchResponse:
        if not await self.repository.has_searchable_chunks(token_hash, csrf, course_id):
            return SearchResponse(items=[], total=0)

        try:
            vector = await run_sync(self.query_embedding.query_vector, request.query)
        except ContractError as error:
            if error.code != "EMBEDDING_FAILED":
                raise
            raise ContractError("SERVICE_UNAVAILABLE", "本地检索模型暂不可用。", True) from None

        chunks = await self.repository.search_chunks(token_hash, csrf, course_id, vector)
        chunks_by_id = {chunk.source.chunk_id: chunk for chunk in chunks}
        ranked = await run_sync(
            rank_material_chunks,
            request.query,
            [
                (chunk_id, chunk.text, chunk.cosine_score)
                for chunk_id, chunk in chunks_by_id.items()
            ],
        )
        page = ranked[request.offset : request.offset + request.limit]
        return SearchResponse(
            items=[
                SearchHit(
                    chunk_id=chunk_id,
                    text=chunks_by_id[chunk_id].text[:2000],
                    score=score,
                    source=chunks_by_id[chunk_id].source,
                )
                for chunk_id, score in page
            ],
            total=len(ranked),
        )

    async def reprocess(
        self, token_hash: bytes, csrf: str | None, material_id: str, request: ReprocessRequest
    ) -> JobReceipt:
        if "\x00" in request.idempotency_key:
            raise ContractError("INVALID_INPUT", "幂等键包含不支持的字符。")
        body = request.model_dump_json(exclude={"idempotency_key"})
        return await self.repository.reprocess(
            token_hash, csrf, material_id, request, sha256(body.encode("utf-8")).digest()
        )

    async def preview_delete(self, token_hash: bytes, material_id: str) -> DeletePreview:
        snapshot = await self.repository.delete_snapshot(token_hash, material_id)
        if self.signer is None:
            raise ContractError("SERVICE_UNAVAILABLE", "资料删除预览尚未配置。")
        expires = snapshot.now.astimezone(UTC).replace(microsecond=0) + DELETE_PREVIEW_TTL
        claims = DeletePreviewClaims(
            user_id=snapshot.user_id,
            resource_type="material",
            resource_id=snapshot.material_id,
            revision=snapshot.revision,
            impact_hash=snapshot.impact.fingerprint(),
            expires_at=expires,
        )
        warnings = []
        removed = len(snapshot.impact.removed_point_ids)
        if removed:
            warnings.append(f"将永久删除仅来自这份资料的 {removed} 个自动知识点及其掌握记录。")
        if len(snapshot.impact.knowledge_point_ids) > removed:
            warnings.append("共享知识点和手动创建的知识点将保留，仅解除对本资料的引用。")
        if snapshot.impact.note_ids:
            warnings.append(f"将同时删除 {len(snapshot.impact.note_ids)} 条个人笔记。")
        return DeletePreview(
            resource_type="material",
            resource_id=material_id,
            delete_token=self.signer.sign(claims),
            expires_at=expires,
            counts=snapshot.counts(),
            affected_task_keys=list(snapshot.impact.affected_task_keys),
            warnings=warnings,
        )

    async def confirm_delete(
        self,
        token_hash: bytes,
        csrf: str | None,
        material_id: str,
        delete_token: str,
        idempotency_key: str,
    ) -> DeleteResponse:
        if "\x00" in idempotency_key:
            raise ContractError("INVALID_INPUT", "幂等键包含不支持的字符。")
        return await self.repository.delete_material(
            token_hash,
            csrf,
            material_id,
            delete_token,
            idempotency_key,
            sha256(delete_token.encode("utf-8")).digest(),
        )
