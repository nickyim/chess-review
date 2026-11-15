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
