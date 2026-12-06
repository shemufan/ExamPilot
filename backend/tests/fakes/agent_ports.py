from collections.abc import Mapping
from dataclasses import dataclass, field

from app.application.ports import ToolError
from app.application.schemas.agent.common import SourceRef
from app.application.schemas.internal import JobContext, ModelRequest, ModelResponse, SearchResult


@dataclass
class FakeModelPort:
    response: ModelResponse | BaseException
    calls: list[tuple[JobContext, ModelRequest]] = field(default_factory=list, init=False)

    async def generate_structured(self, ctx: JobContext, request: ModelRequest) -> ModelResponse:
        self.calls.append((ctx, request))
        if isinstance(self.response, BaseException):
            raise self.response
        return self.response


@dataclass
class FakeReadTools:
    search_result: SearchResult | ToolError
    sources: Mapping[str, SourceRef | ToolError] = field(default_factory=dict)

    async def search_course_chunks(
        self, ctx: JobContext, course_id: str, query: str, top_k: int = 5
    ) -> SearchResult:
        if isinstance(self.search_result, ToolError):
            raise self.search_result
        return self.search_result

    async def resolve_source(self, ctx: JobContext, chunk_id: str) -> SourceRef:
        source = self.sources.get(chunk_id)
        if isinstance(source, ToolError):
            raise source
        if source is None:
            raise ToolError("NOT_FOUND", "未找到来源。", False)
        if not source.valid:
            raise ToolError("INVALID_SOURCE", "来源已失效。", False)
        return source
