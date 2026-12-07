from datetime import UTC, date, datetime, timedelta
from hashlib import sha256

import pytest
from fastapi.testclient import TestClient

from app.application.schemas.api.generated import Availability, AvailabilityPutRequest
from app.application.services.accounts_courses.availability_write import AvailabilityWriteService
from app.config import Settings
from app.entrypoints.api.dependencies import get_availability_write_service
from app.entrypoints.api.main import create_app

ORIGIN = "https://availability.example"
SESSION_TOKEN = "a" * 43
CSRF_TOKEN = "test_csrf"
PATH = "/api/availability"
BASE = {
    "revision": 0,
    "timezone": "Asia/Tokyo",
    "planningStartAt": "2026-12-06T19:00:00+09:00",
    "dailyLimitMinutes": 180,
    "weeklySlots": [],
    "dateOverrides": [],
}


class RecordingAvailabilityWrites:
    def __init__(self) -> None:
        self.requests: list[tuple[bytes, str | None, AvailabilityPutRequest]] = []

    async def replace_availability(
        self, token_hash: bytes, csrf_token: str | None, payload: AvailabilityPutRequest
    ) -> tuple[Availability, int]:
        self.requests.append((token_hash, csrf_token, payload))
        saved = Availability.model_validate_json(payload.model_dump_json())
        return saved.model_copy(update={"revision": 1}), 2


@pytest.fixture
def availability_client():
    repository = RecordingAvailabilityWrites()
    app = create_app(Settings(app_env="test"))
    service = AvailabilityWriteService(repository)
    app.dependency_overrides[get_availability_write_service] = lambda: service
    with TestClient(
        app,
        base_url=ORIGIN,
        cookies={"ep_session": SESSION_TOKEN},
        headers={"Origin": ORIGIN, "X-CSRF-Token": CSRF_TOKEN},
    ) as client:
        yield client, repository


def test_availability_write_normalizes_times_and_keeps_empty_date_overrides(availability_client):
    client, repository = availability_client
    weekly = [
        {"weekday": 1, "start": "21:00", "end": "24:00"},
        {"weekday": 2, "start": "09:00", "end": "10:00"},
        {"weekday": 1, "start": "18:00", "end": "21:00"},
    ]
    overrides = [
        {"date": "2026-12-13", "slots": [], "dailyLimitMinutes": 0},
        {"date": "2026-12-12", "slots": [{"start": "09:00", "end": "10:00"}]},
    ]
    response = client.put(PATH, json={**BASE, "weeklySlots": weekly, "dateOverrides": overrides})

    assert response.status_code == 200, response.text
    assert response.headers["Cache-Control"] == "no-store"
    assert response.json() == {
        "availability": {
            **BASE,
            "revision": 1,
            "planningStartAt": "2026-12-06T10:00:00Z",
            "weeklySlots": [weekly[2], weekly[0], weekly[1]],
            "dateOverrides": [{**overrides[1], "dailyLimitMinutes": None}, overrides[0]],
        },
        "inputRevision": 2,
        "planImpact": {"reviewSuggested": False, "affectedTaskKeys": [], "reasons": []},
    }
    [(token_hash, csrf_token, payload)] = repository.requests
    assert (token_hash, csrf_token) == (sha256(SESSION_TOKEN.encode("ascii")).digest(), CSRF_TOKEN)
    assert payload.planning_start_at == datetime(2026, 12, 6, 10, tzinfo=UTC)
    assert payload.date_overrides[0].date == date(2026, 12, 12)


@pytest.mark.parametrize(
    "changes",
    [
        {"timezone": "Unknown/Zone"},
        {"planningStartAt": "2026-12-06T19:00:00"},
        {"planningStartAt": "0001-01-01T00:00:00+01:00"},
        {"planningStartAt": "2026-12-06T19:00:20+09:00"},
        {"dailyLimitMinutes": 1441},
        {"dailyLimitMinutes": "180"},
        {"weeklySlots": [{"weekday": 1, "start": "23:00", "end": "01:00"}]},
        {
            "weeklySlots": [
                {"weekday": 1, "start": "10:00", "end": "12:00"},
                {"weekday": 1, "start": "09:00", "end": "11:00"},
            ]
        },
        {
            "weeklySlots": [
                {"weekday": 1, "start": f"{hour:02d}:00", "end": f"{hour + 1:02d}:00"}
                for hour in range(13)
            ]
        },
        {"dateOverrides": [{"date": "2026-02-30", "slots": []}]},
        {"dateOverrides": [{"date": "1797033600", "slots": []}]},
        {"dateOverrides": [{"date": "2026-12-12", "slots": []}] * 2},
        {
            "dateOverrides": [
                {
                    "date": "2026-12-12",
                    "slots": [
                        {"start": "09:00", "end": "12:00"},
                        {"start": "10:00", "end": "11:00"},
                    ],
                }
            ]
        },
        {
            "dateOverrides": [
                {"date": (date(2026, 12, 12) + timedelta(days=day)).isoformat(), "slots": []}
                for day in range(91)
            ]
        },
    ],
)
def test_availability_write_rejects_invalid_configuration(availability_client, changes):
    client, repository = availability_client
    response = client.put(PATH, json={**BASE, **changes})

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "INVALID_INPUT"
    assert not repository.requests


def test_availability_write_requires_session_and_same_origin(availability_client):
    client, repository = availability_client
    cross_origin = client.put(PATH, json=BASE, headers={"Origin": "https://other.example"})
    client.cookies.clear()
    signed_out = client.put(PATH, json=BASE)

    assert (cross_origin.status_code, signed_out.status_code) == (403, 401)
    assert not repository.requests
