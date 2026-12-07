from contextlib import contextmanager

from fastapi.testclient import TestClient

from app.application.errors import ContractError
from app.entrypoints.api.dependencies import get_health_service
from app.entrypoints.api.main import create_app


@contextmanager
def api_client():
    with TestClient(create_app()) as client:
        yield client


def test_liveness_does_not_require_database():
    with api_client() as client:
        response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "service": "exampilot-api"}
    assert response.headers["X-Request-Id"]


def test_database_unavailable_is_retryable_and_sanitized():
    class UnavailableHealth:
        async def check_database(self):
            raise ContractError("SERVICE_UNAVAILABLE", "数据库暂不可用。", True)

    app = create_app()
    app.dependency_overrides[get_health_service] = UnavailableHealth
    with TestClient(app) as client:
        response = client.get("/api/health/db")
    assert response.status_code == 503
    error = response.json()["error"]
    assert error["code"] == "SERVICE_UNAVAILABLE"
    assert error["retryable"] is True
    assert error["details"] == {}
    assert error["requestId"] == response.headers["X-Request-Id"]


def test_missing_business_route_is_not_success():
    with api_client() as client:
        response = client.get("/api/materials/material_01/delete-preview")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "NOT_FOUND"


def test_internal_error_does_not_expose_secrets():
    app = create_app()

    @app.get("/test-error")
    async def broken_route():
        raise RuntimeError("password=private")

    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.get("/test-error")
    assert response.status_code == 500
    assert "private" not in response.text
    assert response.json()["error"]["code"] == "INTERNAL_ERROR"
    assert response.headers["X-Request-Id"]
