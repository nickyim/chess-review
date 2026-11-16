"""
Sliding-window rate limiters, exposed as FastAPI dependencies.

Two backends behind the same interface (`hit(key) -> seconds to wait or 0`):
- PostgresSlidingWindowLimiter (default): hits are rows in rate_limit_events,
  so limits hold across several API processes/instances.
- SlidingWindowLimiter: in-process memory; only correct for a single process.
Pick with RATE_LIMIT_BACKEND = "postgres" | "memory".
"""

import threading
import time
from collections import defaultdict, deque
from typing import Callable, Deque, Dict

import random

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import text

from core.auth import get_current_user
from core.config import settings


class SlidingWindowLimiter:
    def __init__(self, limit: int, window_seconds: float = 60.0):
        self.limit = limit
        self.window = window_seconds
        self._hits: Dict[str, Deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def hit(self, key: str) -> float:
        """Record a hit. Returns 0 if allowed, else seconds until a slot frees up."""
        now = time.monotonic()
        with self._lock:
            hits = self._hits[key]
            while hits and now - hits[0] >= self.window:
                hits.popleft()
            if len(hits) >= self.limit:
                return self.window - (now - hits[0])
            hits.append(now)
            if len(self._hits) > 10_000:
                self._prune(now)
            return 0.0

    def _prune(self, now: float) -> None:
        for key in [k for k, v in self._hits.items() if not v or now - v[-1] >= self.window]:
            del self._hits[key]


class PostgresSlidingWindowLimiter:
    """Sliding window stored in Postgres, shared by every API process.

    Each check runs in one short transaction holding an advisory lock on
    (bucket, key), so concurrent requests for the same key are counted exactly.
    """

    def __init__(self, bucket: str, limit: int, window_seconds: float = 60.0, engine=None):
        self.bucket = bucket
        self.limit = limit
        self.window = window_seconds
        self._engine = engine

    @property
    def engine(self):
        if self._engine is None:
            from db.database import engine
            self._engine = engine
        return self._engine

    def hit(self, key: str) -> float:
        params = {"b": self.bucket, "k": str(key)[:128], "w": self.window, "lim": self.limit}
        with self.engine.begin() as conn:
            conn.execute(text("SELECT pg_advisory_xact_lock(hashtext(:b || ':' || :k))"), params)
            conn.execute(text(
                "DELETE FROM rate_limit_events WHERE bucket = :b AND key = :k "
                "AND created_at <= now() - make_interval(secs => :w)"
            ), params)
            count, oldest_wait = conn.execute(text(
                "SELECT count(*), EXTRACT(EPOCH FROM (min(created_at) + make_interval(secs => :w) - now())) "
                "FROM rate_limit_events WHERE bucket = :b AND key = :k"
            ), params).one()
            if count >= self.limit:
                return max(float(oldest_wait or 0), 0.001)
            conn.execute(text("INSERT INTO rate_limit_events (bucket, key) VALUES (:b, :k)"), params)
            if random.random() < 0.01:
                # Occasionally sweep keys that stopped making requests.
                conn.execute(text(
                    "DELETE FROM rate_limit_events WHERE created_at < now() - interval '1 day'"
                ))
        return 0.0


def make_limiter(bucket: str, limit: int, window_seconds: float = 60.0):
    if settings.RATE_LIMIT_BACKEND == "memory":
        return SlidingWindowLimiter(limit, window_seconds)
    return PostgresSlidingWindowLimiter(bucket, limit, window_seconds)


def per_user_limit(limit: int, window_seconds: float = 60.0, bucket: str = "user") -> Callable:
    """FastAPI dependency: authenticates the user and enforces a per-user limit.
    `bucket` names the limit, so different endpoints count separately."""
    limiter = make_limiter(bucket, limit, window_seconds)

    def dependency(current_user=Depends(get_current_user)):
        retry_after = limiter.hit(str(current_user.id))
        if retry_after:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Too many analysis requests, slow down",
                headers={"Retry-After": str(max(1, int(retry_after + 0.999)))},
            )
        return current_user

    return dependency


def per_ip_limit(limit: int, window_seconds: float = 60.0, bucket: str = "ip") -> Callable:
    """FastAPI dependency for unauthenticated routes (login/register/refresh)."""
    limiter = make_limiter(bucket, limit, window_seconds)

    def dependency(request: Request) -> None:
        ip = request.client.host if request.client else "unknown"
        retry_after = limiter.hit(ip)
        if retry_after:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Too many attempts, please wait and try again",
                headers={"Retry-After": str(max(1, int(retry_after + 0.999)))},
            )

    return dependency
