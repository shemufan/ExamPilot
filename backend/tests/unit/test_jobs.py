from datetime import UTC, datetime, timedelta
from email.utils import format_datetime

import pytest
from fastapi.testclient import TestClient

from app.entrypoints.api.main import create_app
from app.infrastructure.material_model import _retry_delay


@pytest.mark.parametrize(
    ("value", "expected"), [("3", 3), ("60", 60), ("00060", 60), ("", 0), ("bad", 0)]
)
def test_retry_after_preserves_provider_delay(value, expected):
    assert _retry_delay(value) == expected


def test_retry_after_accepts_an_absolute_provider_deadline():
    deadline = format_datetime(datetime.now(UTC) + timedelta(seconds=90), usegmt=True)
    assert 88 <= _retry_delay(deadline) <= 90


def test_job_api_registers_four_operations_with_the_contract_ids():
    app = create_app()
    client = TestClient(app, base_url="https://jobs.example")
    paths = client.get("/api/openapi.json").json()["paths"]
    assert paths["/api/jobs"]["get"]["operationId"] == "api35"
    assert paths["/api/jobs/{jobId}"]["get"]["operationId"] == "api36"
    assert paths["/api/jobs/{jobId}/retry"]["post"]["operationId"] == "api37"
    assert paths["/api/jobs/{jobId}/cancel"]["post"]["operationId"] == "api38"
    assert client.get("/api/jobs").status_code == 401
