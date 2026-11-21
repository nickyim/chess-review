"""
Analysis job queue.

`JobQueue` is the interface the API and workers use; `PostgresJobQueue` is the
implementation (jobs are rows in `analysis_jobs`). Keeping callers on the
interface means the queue could move to Redis (RQ/arq) later without touching
the API or the worker loop.

Semantics
- At-least-once: a job can run more than once (lease expiry, retries), so
  saving results is idempotent (analyses.job_id is unique; saves upsert).
- Claiming: SELECT ... FOR UPDATE SKIP LOCKED, so concurrent workers never
  claim the same job and never block each other.
- Ordering: priority (user before background), then users with nothing
  running before users who already have a job running (turn-taking), then oldest.
- Leases: a running job's lease is renewed by its worker's heartbeat. A job
  whose lease expired is re-queued (or failed once attempts are used up).
"""

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Dict, Optional, Protocol

from sqlalchemy import text
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.orm import Session

from core.config import settings
from db.models import AnalysisJob

PRIORITY_USER = 0        # someone is waiting for the result
PRIORITY_BACKGROUND = 1  # re-analysis, bulk imports, deeper re-checks

ACTIVE_STATUSES = ("queued", "running")


@dataclass
class ClaimedJob:
    id: int
    public_id: str
    game_id: int
    user_id: int
    rating_override: Optional[int]
    attempts: int
    max_attempts: int


class TooManyActiveJobs(Exception):
    """The user already has the maximum number of queued/running analyses."""


class JobQueue(Protocol):
    def enqueue(self, db: Session, game_id: int, user_id: int, *, priority: int = PRIORITY_USER,
                rating_override: Optional[int] = None) -> AnalysisJob: ...
    def claim(self, worker_id: str) -> Optional[ClaimedJob]: ...
    def heartbeat(self, job_id: int, worker_id: str, done: int, total: int) -> bool: ...
    def complete(self, job_id: int, worker_id: str, *, game_id: int, data: Dict[str, Any],
                 engine_data: Dict[str, Any], classifier_version: int,
                 rating_override: Optional[int]) -> None: ...
    def fail_attempt(self, job_id: int, worker_id: str, error: str) -> str: ...
    def release(self, job_id: int, worker_id: str) -> None: ...
    def requeue_expired(self) -> int: ...
    def status(self, public_id: str) -> Optional[Dict[str, Any]]: ...


class PostgresJobQueue:
    def __init__(self, engine: Engine):
        self._engine = engine

    # --- API side ----------------------------------------------------------

    def enqueue(self, db: Session, game_id: int, user_id: int, *, priority: int = PRIORITY_USER,
                rating_override: Optional[int] = None) -> AnalysisJob:
        """Add a job inside the caller's transaction (the caller commits, so a
        new game and its job are saved atomically).

        Enforces the per-user cap on active jobs. The user's row is locked first
        so two simultaneous requests can't both slip under the cap.
        """
        db.execute(text("SELECT id FROM users WHERE id = :uid FOR UPDATE"), {"uid": user_id})
        active = db.execute(
            text("SELECT count(*) FROM analysis_jobs WHERE user_id = :uid AND status IN ('queued', 'running')"),
            {"uid": user_id},
        ).scalar_one()
        if active >= settings.ANALYSIS_MAX_ACTIVE_JOBS_PER_USER:
            raise TooManyActiveJobs()

        job = AnalysisJob(
            public_id=str(uuid.uuid4()),
            game_id=game_id,
            user_id=user_id,
            priority=priority,
            status="queued",
            rating_override=rating_override,
            max_attempts=settings.ANALYSIS_MAX_ATTEMPTS,
        )
        db.add(job)
        db.flush()
        return job

    def status(self, public_id: str) -> Optional[Dict[str, Any]]:
        """Current state of a job, for the progress stream."""
        with self._engine.connect() as conn:
            row = conn.execute(text(
                "SELECT id, game_id, user_id, status, progress_done, progress_total, error, priority, created_at "
                "FROM analysis_jobs WHERE public_id = :pid"
            ), {"pid": public_id}).mappings().first()
            if not row:
                return None
            result = dict(row)
            result["queue_position"] = (
                self._queue_position(conn, row["priority"], row["created_at"], row["id"])
                if row["status"] == "queued" else None
            )
            return result

    @staticmethod
    def _queue_position(conn: Connection, priority: int, created_at: datetime, job_id: int) -> int:
        """1-based position among queued jobs (approximate: ignores turn-taking)."""
        ahead = conn.execute(text(
            "SELECT count(*) FROM analysis_jobs WHERE status = 'queued' AND "
            "(priority < :p OR (priority = :p AND (created_at, id) < (:c, :id)))"
        ), {"p": priority, "c": created_at, "id": job_id}).scalar_one()
        return ahead + 1

    # --- Worker side -------------------------------------------------------

    def requeue_expired(self) -> int:
        """Jobs whose worker went silent: back to the queue, or failed if out of attempts."""
        with self._engine.begin() as conn:
            return self._requeue_expired(conn)

    @staticmethod
    def _requeue_expired(conn: Connection) -> int:
        result = conn.execute(text(
            """
            UPDATE analysis_jobs SET
              status = CASE WHEN attempts >= max_attempts THEN 'failed' ELSE 'queued' END,
              error = CASE WHEN attempts >= max_attempts
                           THEN 'Analysis worker stopped responding' ELSE error END,
              finished_at = CASE WHEN attempts >= max_attempts THEN now() ELSE NULL END,
              worker_id = NULL,
              lease_expires_at = NULL
            WHERE status = 'running' AND lease_expires_at < now()
            """
        ))
        return result.rowcount or 0

    def claim(self, worker_id: str) -> Optional[ClaimedJob]:
        with self._engine.begin() as conn:
            self._requeue_expired(conn)
            row = conn.execute(text(
                """
                WITH next_job AS (
                  SELECT j.id FROM analysis_jobs j
                  WHERE j.status = 'queued'
                  ORDER BY
                    j.priority,
                    EXISTS (SELECT 1 FROM analysis_jobs r
                            WHERE r.user_id = j.user_id AND r.status = 'running'),
                    j.created_at,
                    j.id
                  FOR UPDATE OF j SKIP LOCKED
                  LIMIT 1
                )
                UPDATE analysis_jobs j SET
                  status = 'running',
                  attempts = j.attempts + 1,
                  worker_id = :wid,
                  started_at = now(),
                  lease_expires_at = now() + make_interval(secs => :lease),
                  progress_done = 0,
                  error = NULL
                FROM next_job WHERE j.id = next_job.id
                RETURNING j.id, j.public_id, j.game_id, j.user_id, j.rating_override, j.attempts, j.max_attempts
                """
            ), {"wid": worker_id, "lease": settings.WORKER_LEASE_SECONDS}).mappings().first()
            return ClaimedJob(**row) if row else None

    def heartbeat(self, job_id: int, worker_id: str, done: int, total: int) -> bool:
        """Renew the lease and record progress. False = this worker no longer owns the job."""
        with self._engine.begin() as conn:
            row = conn.execute(text(
                "UPDATE analysis_jobs SET lease_expires_at = now() + make_interval(secs => :lease), "
                "progress_done = :done, progress_total = :total "
                "WHERE id = :id AND worker_id = :wid AND status = 'running' RETURNING id"
            ), {"lease": settings.WORKER_LEASE_SECONDS, "done": done, "total": total,
                "id": job_id, "wid": worker_id}).first()
            return row is not None

    def complete(self, job_id: int, worker_id: str, *, game_id: int, data: Dict[str, Any],
                 engine_data: Dict[str, Any], classifier_version: int,
                 rating_override: Optional[int]) -> None:
        """Save the result and mark the job done, atomically and idempotently.

        Upserts on analyses.job_id, so a job that ran twice (e.g. its lease
        expired while it was still working) leaves exactly one analysis row.
        A valid result is accepted even if another worker has since taken the
        job over; that worker then sees the job is done and stops.
        """
        from sqlalchemy.dialects.postgresql import JSONB
        from sqlalchemy import bindparam

        stmt = text(
            """
            INSERT INTO analyses (game_id, job_id, data, engine_data, classifier_version, rating_override)
            VALUES (:game_id, :job_id, :data, :engine_data, :version, :override)
            ON CONFLICT (job_id) DO UPDATE SET
              data = EXCLUDED.data,
              engine_data = EXCLUDED.engine_data,
              classifier_version = EXCLUDED.classifier_version,
              rating_override = EXCLUDED.rating_override
            """
        ).bindparams(bindparam("data", type_=JSONB), bindparam("engine_data", type_=JSONB))
        with self._engine.begin() as conn:
            conn.execute(stmt, {"game_id": game_id, "job_id": job_id, "data": data,
                                "engine_data": engine_data, "version": classifier_version,
                                "override": rating_override})
            conn.execute(text(
                "UPDATE analysis_jobs SET status = 'done', finished_at = now(), lease_expires_at = NULL, "
                "progress_done = GREATEST(progress_done, progress_total), error = NULL "
                "WHERE id = :id AND status <> 'done'"
            ), {"id": job_id})

    def fail_attempt(self, job_id: int, worker_id: str, error: str) -> str:
        """Record a failed attempt. Returns the job's new status ('queued' to retry, or 'failed')."""
        with self._engine.begin() as conn:
            row = conn.execute(text(
                """
                UPDATE analysis_jobs SET
                  status = CASE WHEN attempts >= max_attempts THEN 'failed' ELSE 'queued' END,
                  finished_at = CASE WHEN attempts >= max_attempts THEN now() ELSE NULL END,
                  error = :error, worker_id = NULL, lease_expires_at = NULL
                WHERE id = :id AND worker_id = :wid AND status = 'running'
                RETURNING status
                """
            ), {"id": job_id, "wid": worker_id, "error": error[:2000]}).first()
            return row[0] if row else "lost"

    def release(self, job_id: int, worker_id: str) -> None:
        """Give a job back without counting the attempt (graceful shutdown)."""
        with self._engine.begin() as conn:
            conn.execute(text(
                "UPDATE analysis_jobs SET status = 'queued', attempts = GREATEST(attempts - 1, 0), "
                "worker_id = NULL, lease_expires_at = NULL, progress_done = 0 "
                "WHERE id = :id AND worker_id = :wid AND status = 'running'"
            ), {"id": job_id, "wid": worker_id})


def get_queue() -> PostgresJobQueue:
    from db.database import engine
    return PostgresJobQueue(engine)
