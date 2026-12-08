from app.application.ports.jobs import JobCommand, JobQuery, JobRepository
from app.application.schemas.api.generated import Job, JobList, JobReceipt


class JobService:
    def __init__(self, jobs: JobRepository) -> None:
        self.jobs = jobs

    async def get(self, token_hash: bytes, job_id: str) -> Job:
        return await self.jobs.get(token_hash, job_id)

    async def list(self, token_hash: bytes, query: JobQuery) -> JobList:
        return await self.jobs.list(token_hash, query)

    async def cancel(self, command: JobCommand) -> Job:
        return await self.jobs.cancel(command)

    async def retry(self, command: JobCommand) -> JobReceipt:
        return await self.jobs.retry(command)
