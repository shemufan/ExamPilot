from typing import Protocol

from anyio.to_thread import run_sync
from pydantic import ValidationError

from app.application.ports import ContractError, ToolError
from app.application.ports.materials import MaterialQueryEmbedding
from app.application.schemas.agent.common import SourceRef
from app.application.schemas.internal import (
    JobContext,
    ResolveSourceParams,
    SearchCourseChunksParams,
    SearchResult,
)

MATERIAL_TOOL_LIMIT = 30


class MaterialToolStore(Protocol):
    async def take_tool_call(self, ctx: JobContext) -> None: ...

    async def search_published_chunks(
        self, ctx: JobContext, course_id: str, vector: list[float], top_k: int
    ) -> SearchResult: ...

    async def resolve_job_evidence(self, ctx: JobContext, chunk_id: str) -> SourceRef: ...


class MaterialReadTools:
    def __init__(
        self, context: JobContext, store: MaterialToolStore, embedding: MaterialQueryEmbedding
    ) -> None:
        self.context = context
        self.store = store
        self.embedding = embedding

    def _check_context(self, ctx: JobContext) -> None:
        if ctx != self.context:
            raise ToolError("FORBIDDEN", "工具已绑定其他任务。", False)

    async def search_course_chunks(
        self, ctx: JobContext, course_id: str, query: str, top_k: int = 5
    ) -> SearchResult:
        self._check_context(ctx)
        try:
            await self.store.take_tool_call(ctx)
            params = SearchCourseChunksParams(course_id=course_id, query=query, top_k=top_k)
            if params.course_id not in ctx.allowed_course_ids:
                raise ToolError("FORBIDDEN", "课程超出本次任务的授权范围。", False)
            vector = await run_sync(self.embedding.query_vector, params.query)
            return await self.store.search_published_chunks(
                ctx, params.course_id, vector, params.top_k
            )
        except ValidationError:
            raise ToolError("INVALID_INPUT", "检索参数不符合工具契约。", False) from None
        except ContractError as error:
            raise ToolError(error.code, str(error), error.retryable) from None

    async def resolve_source(self, ctx: JobContext, chunk_id: str) -> SourceRef:
        self._check_context(ctx)
        try:
            await self.store.take_tool_call(ctx)
            params = ResolveSourceParams(chunk_id=chunk_id)
            return await self.store.resolve_job_evidence(ctx, params.chunk_id)
        except ValidationError:
            raise ToolError("INVALID_INPUT", "来源 ID 不符合工具契约。", False) from None
        except ContractError as error:
            raise ToolError(error.code, str(error), error.retryable) from None
