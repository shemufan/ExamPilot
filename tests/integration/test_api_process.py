import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pytest

pytestmark = pytest.mark.integration
BACKEND = Path(__file__).resolve().parents[2] / "backend"


@pytest.mark.skipif(
    not os.getenv("TEST_DATABASE_URL"),
    reason="Set TEST_DATABASE_URL to an isolated, migrated PostgreSQL database",
)
def test_uvicorn_process_connects_to_postgres_with_explicit_loop_factory(tmp_path):
    database_url = os.environ["TEST_DATABASE_URL"]
    with socket.socket() as reservation:
        reservation.bind(("127.0.0.1", 0))
        port = reservation.getsockname()[1]
    environment = {**os.environ, "DATABASE_URL": database_url}
    with (tmp_path / "api.log").open("w", encoding="utf-8") as log:
        process = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "app.entrypoints.api.main:app",
                "--host",
                "127.0.0.1",
                "--port",
                str(port),
                "--loop",
                "app.infrastructure.db.session:create_event_loop",
                "--no-access-log",
            ],
            cwd=BACKEND,
            env=environment,
            stdout=log,
            stderr=log,
            creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0,
        )
        try:
            deadline = time.monotonic() + 30
            with httpx.Client(base_url=f"http://127.0.0.1:{port}", trust_env=False) as client:
                while True:
                    assert process.poll() is None, "API process exited before readiness"
                    try:
                        response = client.get("/api/health", timeout=1)
                    except httpx.TransportError:
                        if time.monotonic() >= deadline:
                            raise
                        time.sleep(0.1)
                    else:
                        assert response.status_code == 200
                        break
                response = client.get("/api/health/db", timeout=5)
                assert response.status_code == 200, response.text
                assert response.json() == {"status": "ok", "database": "ok", "pgvector": "ok"}
                assert response.headers["X-Request-Id"]
        finally:
            if process.poll() is None:
                process.terminate()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)
