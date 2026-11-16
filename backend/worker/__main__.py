"""Entry point: `python -m worker` (from backend/)."""

import logging

from core.config import settings
from engine.stockfish_runner import engine_pool
from jobs.queue import get_queue
from worker.runner import Worker


def main() -> None:
    logging.basicConfig(
        level=getattr(logging, settings.LOG_LEVEL.upper()),
        format="%(asctime)s - worker - %(levelname)s - %(message)s",
    )
    worker = Worker(get_queue())
    worker.install_signal_handlers()
    try:
        worker.run_forever()
    finally:
        engine_pool.close()


if __name__ == "__main__":
    main()
