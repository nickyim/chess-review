from core.rate_limit import SlidingWindowLimiter


def test_allows_up_to_limit_then_blocks():
    limiter = SlidingWindowLimiter(limit=3, window_seconds=60)
    assert [limiter.hit("a") for _ in range(3)] == [0.0, 0.0, 0.0]
    assert limiter.hit("a") > 0


def test_limits_are_per_key():
    limiter = SlidingWindowLimiter(limit=1, window_seconds=60)
    assert limiter.hit("a") == 0.0
    assert limiter.hit("b") == 0.0
    assert limiter.hit("a") > 0


def test_window_expires():
    limiter = SlidingWindowLimiter(limit=1, window_seconds=0.05)
    assert limiter.hit("a") == 0.0
    assert limiter.hit("a") > 0
    import time; time.sleep(0.06)
    assert limiter.hit("a") == 0.0


# --- Postgres-backed limiter (shared across API processes) -------------------

def _pg_limiter(limit, window=60.0):
    from tests.dbutil import require_db, truncate_all
    require_db()
    truncate_all()
    from core.rate_limit import PostgresSlidingWindowLimiter
    return PostgresSlidingWindowLimiter("test", limit, window)


def test_postgres_limiter_blocks_over_limit():
    limiter = _pg_limiter(3)
    assert [limiter.hit("k") for _ in range(3)] == [0.0, 0.0, 0.0]
    wait = limiter.hit("k")
    assert 0 < wait <= 60
    assert limiter.hit("other") == 0.0  # keys are independent


def test_postgres_limiter_is_shared_between_instances():
    from core.rate_limit import PostgresSlidingWindowLimiter
    a = _pg_limiter(2)
    b = PostgresSlidingWindowLimiter("test", 2, 60.0)  # e.g. another API process
    assert a.hit("k") == 0.0 and b.hit("k") == 0.0
    assert a.hit("k") > 0 and b.hit("k") > 0


def test_postgres_limiter_window_expires():
    import time
    limiter = _pg_limiter(1, window=0.3)
    assert limiter.hit("k") == 0.0
    assert limiter.hit("k") > 0
    time.sleep(0.35)
    assert limiter.hit("k") == 0.0
