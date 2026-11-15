"""
Minimal in-process sliding-window rate limiter.

Good enough for a single API process. If the backend is ever run with
multiple workers/instances, move this to Redis so limits are shared.
"""

import threading
import time
from collections import defaultdict, deque
from typing import Callable, Deque, Dict

from fastapi import Depends, HTTPException, Request, status

from core.auth import get_current_user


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


def per_user_limit(limit: int, window_seconds: float = 60.0) -> Callable:
    """FastAPI dependency: authenticates the user and enforces a per-user limit."""
    limiter = SlidingWindowLimiter(limit, window_seconds)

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


def per_ip_limit(limit: int, window_seconds: float = 60.0) -> Callable:
    """FastAPI dependency for unauthenticated routes (login/register/refresh)."""
    limiter = SlidingWindowLimiter(limit, window_seconds)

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
