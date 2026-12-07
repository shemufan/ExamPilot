from hashlib import sha256

from fastapi.testclient import TestClient

from app.application.schemas.api.generated import Availability
from app.application.services.accounts_courses.availability_read import AvailabilityReadService
from app.config import Settings
from app.entrypoints.api.dependencies import get_availability_read_service
from app.entrypoints.api.main import create_app

SESSION_TOKEN = "a" * 43


class UnconfiguredAvailability:
    def __init__(self) -> None:
        self.tokens: list[bytes] = []

    async def get_availability(self, token_hash: bytes) -> Availability | None:
        self.tokens.append(token_hash)
        return None


def test_availability_read_returns_contract_defaults_for_unconfigured_accounts():
    repository = UnconfiguredAvailability()
    app = create_app(Settings(app_env="test"))
    service = AvailabilityReadService(repository)
    app.dependency_overrides[get_availability_read_service] = lambda: service

    with TestClient(app, base_url="https://availability.example") as client:
        client.cookies.set("ep_session", SESSION_TOKEN)
        response = client.get("/api/availability")

    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "no-store"
    assert response.json() == {
        "revision": 0,
        "timezone": "Asia/Shanghai",
        "planningStartAt": None,
        "dailyLimitMinutes": 0,
        "weeklySlots": [],
        "dateOverrides": [],
    }
    assert repository.tokens == [sha256(SESSION_TOKEN.encode("ascii")).digest()]


def test_availability_read_requires_an_authenticated_session():
    app = create_app(Settings(app_env="test"))
    with TestClient(app, base_url="https://availability.example") as client:
        response = client.get("/api/availability")

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "UNAUTHENTICATED"
