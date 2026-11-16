"""
Analysis worker: claims jobs from the queue, runs Stockfish, saves results.

Run with `python -m worker` from backend/ (or `make worker`). Run more
processes, on this machine or others, for more throughput; each has its own
Stockfish pool (STOCKFISH_POOL_SIZE engines).

Shutdown: the first SIGTERM/SIGINT stops claiming new jobs and lets the
current one finish; a second one cancels the current job and releases it back
to the queue (the attempt isn't counted).
"""

import logging
import os
import signal
import socket
import threading
import time
from typing import Callable, Optional

from sqlalchemy import text

from analysis.labelling import CLASSIFIER_VERSION, classify_game
from analysis.run import AnalysisCancelled, compute_engine_data
from core.config import settings
from jobs.queue import ClaimedJob, JobQueue

logger = logging.getLogger(__name__)


def default_worker_id() -> str:
    return f"{socket.gethostname()}:{os.getpid()}"


class _Heartbeat(threading.Thread):
    """Renews the job's lease and publishes progress while the analysis runs.

    Progress is written at most about once a second (and the lease renewed with
    it); with no progress the lease is still renewed every
    WORKER_HEARTBEAT_SECONDS. If the renewal reports the job is no longer ours,
    `lost` is set and the analysis is cancelled.
    """

    def __init__(self, queue: JobQueue, job: ClaimedJob, worker_id: str):
        super().__init__(daemon=True, name=f"heartbeat-{job.id}")
        self.queue, self.job, self.worker_id = queue, job, worker_id
        self.done = 0
        self.total = 0
        self.lost = threading.Event()
        self._halt = threading.Event()
        self._written = (-1, -1)

    def progress(self, done: int, total: int) -> None:
        self.done, self.total = done, total

    def stop(self) -> None:
        self._halt.set()

    def run(self) -> None:
        last_write = 0.0
        while not self._halt.is_set():
            now = time.monotonic()
            changed = (self.done, self.total) != self._written
            if changed or now - last_write >= settings.WORKER_HEARTBEAT_SECONDS:
                try:
                    if not self.queue.heartbeat(self.job.id, self.worker_id, self.done, self.total):
                        logger.warning("Lost lease on job %s; cancelling", self.job.id)
                        self.lost.set()
                        return
                    self._written = (self.done, self.total)
                    last_write = now
                except Exception:
                    logger.exception("Heartbeat failed for job %s", self.job.id)
            self._halt.wait(min(1.0, settings.WORKER_HEARTBEAT_SECONDS))


def load_pgn(job: ClaimedJob) -> str:
    from db.database import engine
    with engine.connect() as conn:
        pgn = conn.execute(text("SELECT pgn FROM games WHERE id = :id"), {"id": job.game_id}).scalar()
    if not pgn:
        raise ValueError(f"Game {job.game_id} has no PGN")
    return pgn


class Worker:
    def __init__(self, queue: JobQueue, worker_id: Optional[str] = None,
                 analyze: Callable = compute_engine_data, pgn_loader: Callable = load_pgn):
        self.queue = queue
        self.worker_id = worker_id or default_worker_id()
        self.analyze = analyze
        self.load_pgn = pgn_loader
        self.stopping = threading.Event()   # stop claiming new jobs
        self.abort = threading.Event()      # cancel the current job too

    # --- signals -------------------------------------------------------

    def install_signal_handlers(self) -> None:
        def handle(signum, _frame):
            if self.stopping.is_set():
                logger.info("Second signal: cancelling current job and releasing it")
                self.abort.set()
            else:
                logger.info("Shutting down after the current job (signal again to abort it)")
                self.stopping.set()
        signal.signal(signal.SIGTERM, handle)
        signal.signal(signal.SIGINT, handle)

    # --- main loop -----------------------------------------------------

    def run_forever(self) -> None:
        logger.info("Worker %s started", self.worker_id)
        while not self.stopping.is_set():
            if not self.run_once():
                self.stopping.wait(settings.WORKER_POLL_SECONDS)
        logger.info("Worker %s stopped", self.worker_id)

    def run_once(self) -> bool:
        """Claim and process one job. Returns False if the queue was empty."""
        job = self.queue.claim(self.worker_id)
        if not job:
            return False
        self.process(job)
        return True

    def process(self, job: ClaimedJob) -> str:
        """Run one claimed job to an outcome: done | queued (retry) | failed | released | lost."""
        logger.info("Job %s (game %s) attempt %s/%s", job.id, job.game_id, job.attempts, job.max_attempts)
        heartbeat = _Heartbeat(self.queue, job, self.worker_id)
        heartbeat.start()
        deadline = time.monotonic() + settings.WORKER_ATTEMPT_TIMEOUT_SECONDS
        timed_out = threading.Event()

        def should_stop() -> bool:
            if time.monotonic() > deadline:
                timed_out.set()
            return heartbeat.lost.is_set() or self.abort.is_set() or timed_out.is_set()

        started = time.monotonic()
        try:
            pgn = self.load_pgn(job)
            engine_data = self.analyze(pgn, on_progress=heartbeat.progress, should_stop=should_stop)
            data = classify_game(engine_data, job.rating_override)
            heartbeat.stop()
            heartbeat.join(timeout=5)
            self.queue.complete(
                job.id, self.worker_id, game_id=job.game_id, data=data, engine_data=engine_data,
                classifier_version=CLASSIFIER_VERSION, rating_override=job.rating_override,
            )
            logger.info("Job %s done in %.1fs", job.id, time.monotonic() - started)
            return "done"
        except AnalysisCancelled:
            if heartbeat.lost.is_set():
                return "lost"
            if timed_out.is_set():
                return self.queue.fail_attempt(
                    job.id, self.worker_id,
                    f"Analysis timed out after {settings.WORKER_ATTEMPT_TIMEOUT_SECONDS}s")
            self.queue.release(job.id, self.worker_id)
            return "released"
        except Exception as e:
            logger.exception("Job %s failed", job.id)
            return self.queue.fail_attempt(job.id, self.worker_id, f"{type(e).__name__}: {e}")
        finally:
            heartbeat.stop()
