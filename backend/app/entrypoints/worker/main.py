import argparse
import asyncio
import logging
import signal

from app.bootstrap import build_runtime
from app.infrastructure.db.session import configure_event_loop
from app.logging import configure_logging

logger = logging.getLogger(__name__)


async def run_worker(stop: asyncio.Event, check_only: bool = False) -> None:
    runtime = build_runtime()
    configure_logging(runtime.settings.log_level)
    logger.warning("worker_started mode=bootstrap_no_jobs queue=postgresql_not_implemented")
    try:
        if not check_only:
            await stop.wait()
    finally:
        await runtime.close()
        logger.info("worker_stopped")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="ExamPilot bootstrap Worker; no task execution yet."
    )
    parser.add_argument("--check", action="store_true", help="Validate bootstrap then exit.")
    options = parser.parse_args()
    configure_event_loop()

    async def serve() -> None:
        stop = asyncio.Event()
        loop = asyncio.get_running_loop()
        previous_handlers = {}
        for stop_signal in (signal.SIGINT, signal.SIGTERM):
            previous_handlers[stop_signal] = signal.signal(
                stop_signal, lambda *_: loop.call_soon_threadsafe(stop.set)
            )
        try:
            await run_worker(stop, check_only=options.check)
        finally:
            for stop_signal, previous in previous_handlers.items():
                signal.signal(stop_signal, previous)

    asyncio.run(serve())


if __name__ == "__main__":
    main()
