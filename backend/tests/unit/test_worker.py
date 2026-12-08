import asyncio
import subprocess
import sys

from app.entrypoints.worker.main import run_worker


def test_worker_stops_without_consuming_jobs():
    async def exercise():
        stop = asyncio.Event()
        stop.set()
        await asyncio.wait_for(run_worker(stop), timeout=5)

    asyncio.run(exercise())


def test_independent_worker_entrypoint():
    result = subprocess.run(
        [sys.executable, "-m", "app.entrypoints.worker.main", "--check"],
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert result.returncode == 0, result.stderr
    assert "queue=postgresql mode=material_processing" in result.stderr
