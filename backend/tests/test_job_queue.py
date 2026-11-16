"""Queue semantics against a real Postgres: claiming, ordering, leases,
retries, idempotent saves, per-user cap, and the worker loop (fake engine)."""

import threading

import pytest
from sqlalchemy import text

from tests.dbutil import fake_engine_data, make_game, make_user, require_db, truncate_all

require_db()

from analysis.labelling import CLASSIFIER_VERSION, classify_game  # noqa: E402
from analysis.run import AnalysisCancelled  # noqa: E402
from core.config import settings  # noqa: E402
from db.database import SessionLocal, engine  # noqa: E402
from jobs.queue import (  # noqa: E402
    PRIORITY_BACKGROUND, PRIORITY_USER, PostgresJobQueue, TooManyActiveJobs,
)
from worker.runner import Worker  # noqa: E402


@pytest.fixture(autouse=True)
def clean():
    truncate_all()
    yield


@pytest.fixture
def queue():
    return PostgresJobQueue(engine)


def enqueue(queue, user_id, game_id=None, priority=PRIORITY_USER, override=None):
    game_id = game_id or make_game(user_id)
    db = SessionLocal()
    try:
        job = queue.enqueue(db, game_id, user_id, priority=priority, rating_override=override)
        db.commit()
        return job.id
    finally:
        db.close()


def job_row(job_id):
    with engine.connect() as conn:
        return conn.execute(text("select * from analysis_jobs where id = :id"), {"id": job_id}).mappings().one()


def set_lease_expired(job_id):
    with engine.begin() as conn:
        conn.execute(text("update analysis_jobs set lease_expires_at = now() - interval '1 second' where id = :id"),
                     {"id": job_id})


# --- claiming --------------------------------------------------------------

def test_concurrent_workers_never_claim_the_same_job(queue, monkeypatch):
    monkeypatch.setattr(settings, "ANALYSIS_MAX_ACTIVE_JOBS_PER_USER", 100)
    users = [make_user(f"u{i}@x.com") for i in range(5)]
    ids = {enqueue(queue, users[i % 5]) for i in range(30)}
    claimed, lock = [], threading.Lock()

    def worker(n):
        while True:
            job = queue.claim(f"w{n}")
            if not job:
                return
            with lock:
                claimed.append(job.id)

    threads = [threading.Thread(target=worker, args=(n,)) for n in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(claimed) == sorted(ids)  # every job exactly once


def test_priority_then_turn_taking_then_age(queue, monkeypatch):
    monkeypatch.setattr(settings, "ANALYSIS_MAX_ACTIVE_JOBS_PER_USER", 100)
    a, b = make_user("a@x.com"), make_user("b@x.com")
    background = enqueue(queue, b, priority=PRIORITY_BACKGROUND)  # oldest, but background
    a1 = enqueue(queue, a)
    a2 = enqueue(queue, a)
    b1 = enqueue(queue, b)  # newest user job, but b has nothing running

    order = [queue.claim("w").id for _ in range(4)]
    assert order == [a1, b1, a2, background]


def test_empty_queue_returns_none(queue):
    assert queue.claim("w") is None


# --- leases and retries ----------------------------------------------------

def test_expired_lease_requeues_then_fails_after_max_attempts(queue):
    user = make_user("u@x.com")
    job_id = enqueue(queue, user)
    for attempt in (1, 2, 3):
        job = queue.claim("w")
        assert job.id == job_id and job.attempts == attempt
        set_lease_expired(job_id)
        queue.requeue_expired()
    row = job_row(job_id)
    assert row["status"] == "failed"
    assert "stopped responding" in row["error"]
    assert queue.claim("w") is None


def test_failed_attempts_retry_then_fail(queue):
    user = make_user("u@x.com")
    job_id = enqueue(queue, user)
    outcomes = []
    for _ in range(3):
        job = queue.claim("w")
        outcomes.append(queue.fail_attempt(job.id, "w", "boom"))
    assert outcomes == ["queued", "queued", "failed"]
    assert job_row(job_id)["error"] == "boom"


def test_heartbeat_reports_lost_lease(queue):
    user = make_user("u@x.com")
    enqueue(queue, user)
    job = queue.claim("w1")
    assert queue.heartbeat(job.id, "w1", 5, 10) is True
    assert job_row(job.id)["progress_done"] == 5
    set_lease_expired(job.id)
    taken = queue.claim("w2")  # requeues the expired job and claims it
    assert taken.id == job.id
    assert queue.heartbeat(job.id, "w1", 6, 10) is False


def test_release_does_not_count_the_attempt(queue):
    user = make_user("u@x.com")
    enqueue(queue, user)
    job = queue.claim("w")
    queue.release(job.id, "w")
    row = job_row(job.id)
    assert row["status"] == "queued" and row["attempts"] == 0


# --- results ---------------------------------------------------------------

def test_complete_is_idempotent(queue):
    user = make_user("u@x.com")
    game = make_game(user)
    job_id = enqueue(queue, user, game_id=game)
    job = queue.claim("w")
    engine_data = fake_engine_data()
    for marker in ("first", "second"):
        queue.complete(job.id, "w", game_id=game, data={"type": "pgn_comprehensive", "marker": marker},
                       engine_data=engine_data, classifier_version=CLASSIFIER_VERSION, rating_override=None)
    with engine.connect() as conn:
        rows = conn.execute(text("select data from analyses where job_id = :id"), {"id": job_id}).all()
    assert len(rows) == 1 and rows[0][0]["marker"] == "second"
    assert job_row(job_id)["status"] == "done"


# --- per-user cap ----------------------------------------------------------

def test_per_user_active_job_cap(queue):
    user, other = make_user("u@x.com"), make_user("o@x.com")
    for _ in range(settings.ANALYSIS_MAX_ACTIVE_JOBS_PER_USER):
        enqueue(queue, user)
    with pytest.raises(TooManyActiveJobs):
        enqueue(queue, user)
    enqueue(queue, other)  # other users are unaffected

    job = queue.claim("w")  # finish one of the user's jobs -> room for another
    queue.complete(job.id, "w", game_id=job.game_id, data={}, engine_data={}, classifier_version=1,
                   rating_override=None)
    enqueue(queue, user)


# --- worker loop (fake engine) ---------------------------------------------

def make_worker(queue, analyze):
    return Worker(queue, worker_id="test-worker", analyze=analyze, pgn_loader=lambda job: "pgn")


def test_worker_saves_engine_data_and_labels(queue):
    user = make_user("u@x.com")
    game = make_game(user)
    job_id = enqueue(queue, user, game_id=game, override=1900)
    engine_data = fake_engine_data()

    def analyze(pgn, on_progress=None, should_stop=None):
        on_progress(1, 1)
        return engine_data

    assert make_worker(queue, analyze).run_once() is True
    assert job_row(job_id)["status"] == "done"
    with engine.connect() as conn:
        saved = conn.execute(text("select * from analyses where job_id = :id"), {"id": job_id}).mappings().one()
    assert saved["classifier_version"] == CLASSIFIER_VERSION
    assert saved["rating_override"] == 1900
    assert saved["engine_data"] == engine_data
    # Labels stored by the worker == labels recomputed from the stored engine data.
    assert saved["data"] == classify_game(saved["engine_data"], 1900)


def test_worker_failure_is_retried(queue):
    user = make_user("u@x.com")
    job_id = enqueue(queue, user)

    def analyze(pgn, on_progress=None, should_stop=None):
        raise RuntimeError("engine crashed")

    assert make_worker(queue, analyze).process(queue.claim("test-worker")) == "queued"
    row = job_row(job_id)
    assert row["status"] == "queued" and "engine crashed" in row["error"]


def test_worker_attempt_timeout(queue, monkeypatch):
    monkeypatch.setattr(settings, "WORKER_ATTEMPT_TIMEOUT_SECONDS", 0)
    user = make_user("u@x.com")
    job_id = enqueue(queue, user)

    def analyze(pgn, on_progress=None, should_stop=None):
        if should_stop():
            raise AnalysisCancelled()
        raise AssertionError("should have stopped")

    assert make_worker(queue, analyze).process(queue.claim("test-worker")) == "queued"
    assert "timed out" in job_row(job_id)["error"]


def test_worker_abort_releases_job(queue):
    user = make_user("u@x.com")
    job_id = enqueue(queue, user)
    worker = None

    def analyze(pgn, on_progress=None, should_stop=None):
        worker.abort.set()  # second SIGTERM arrives mid-analysis
        if should_stop():
            raise AnalysisCancelled()

    worker = make_worker(queue, analyze)
    assert worker.process(queue.claim("test-worker")) == "released"
    row = job_row(job_id)
    assert row["status"] == "queued" and row["attempts"] == 0


# --- engine work planning (no engine needed) --------------------------------

def test_plan_engine_assignments_covers_every_ply_once():
    from analysis.run import plan_engine_assignments
    for positions, engines in [(73, 2), (10, 3), (1, 4), (5, 5), (0, 2)]:
        plan = plan_engine_assignments(positions, engines)
        flat = [p for block in plan for p in block]
        assert sorted(flat) == list(range(positions))
        assert len(plan) <= max(1, engines)
        for block in plan:  # contiguous blocks, forward order (issue #4 may change this)
            assert block == list(range(block[0], block[0] + len(block)))
