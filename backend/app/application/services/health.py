from app.application.ports import DatabaseProbe


class HealthService:
    def __init__(self, database: DatabaseProbe) -> None:
        self.database = database

    async def check_database(self) -> None:
        await self.database.check()
