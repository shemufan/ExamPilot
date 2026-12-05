from fastapi import Request

from app.application.services.health import HealthService


def get_health_service(request: Request) -> HealthService:
    return request.app.state.runtime.health
