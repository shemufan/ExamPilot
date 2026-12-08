from dataclasses import dataclass, field
from typing import Protocol

from app.application.schemas.api.generated import Job, JobList, JobReceipt
from app.domain.contract_types import JobKind, JobStatus


@dataclass(frozen=True)
class JobQuery:
    status: JobStatus | None = None
    kind: JobKind | None = None
    course_id: str | None = None
    limit: int = 50
    offset: int = 0


@dataclass(frozen=True)
class JobCommand:
    token_hash: bytes = field(repr=False)
    csrf: str | None = field(repr=False)
    job_id: str
    idempotency_key: str
    request_id: str


class JobRepository(Protocol):
    async def get(self, token_hash: bytes, job_id: str) -> Job: ...

    async def list(self, token_hash: bytes, query: JobQuery) -> JobList: ...

    async def cancel(self, command: JobCommand) -> Job: ...

    async def retry(self, command: JobCommand) -> JobReceipt: ...
