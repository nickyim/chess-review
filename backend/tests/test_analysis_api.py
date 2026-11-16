"""API behaviour around the job queue: enqueueing, per-user cap, progress
stream, re-labelling on open, old-format flag, retry, and /api/classify."""

import json
from types import SimpleNamespace

import pytest
from sqlalchemy import bindparam, text
from sqlalchemy.dialects.postgresql import JSONB

from tests.dbutil import SHORT_GAME, fake_engine_data, make_game, make_user, require_db, truncate_all

require_db()

from fastapi.testclient import TestClient  # noqa: E402

from analysis.labelling import CLASSIFIER_VERSION, classify_game  # noqa: E402
from core.auth import get_current_user  # noqa: E402
from core.config import settings  # noqa: E402
from db.database import engine  # noqa: E402
from jobs.queue import PostgresJobQueue  # noqa: E402
from main import app  # noqa: E402


@pytest.fixture(autouse=True)
def clean():
    truncate_all()
    yield
    app.dependency_overrides.clear()


@pytest.fixture
def user_id():
    return make_user("player@x.com")


@pytest.fixture
def client(user_id):
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id=user_id, email="player@x.com")
    with TestClient(app) as c:
        yield c


def insert_analysis(game_id, data, engine_data=None, version=None):
    stmt = text(
        "insert into analyses (game_id, data, engine_data, classifier_version) "
        "values (:g, :d, :e, :v) returning id"
    ).bindparams(bindparam("d", type_=JSONB), bindparam("e", type_=JSONB))
    with engine.begin() as conn:
        return conn.execute(stmt, {"g": game_id, "d": data, "e": engine_data, "v": version}).scalar_one()


def read_events(client, session_id):
    with client.stream("GET", f"/api/games/progress/{session_id}") as r:
        return [json.loads(line[len("data: "):]) for line in r.iter_lines() if line.startswith("data: ")]


# --- enqueueing --------------------------------------------------------------

def test_comprehensive_analysis_queues_a_job(client, user_id):
    r = client.post("/api/games/analyze/comprehensive", json={"pgn": SHORT_GAME, "player_elo": 1800})
    assert r.status_code == 200, r.text
    body = r.json()
    with engine.connect() as conn:
        job = conn.execute(text("select * from analysis_jobs where public_id = :p"),
                           {"p": body["progress_session_id"]}).mappings().one()
    assert job["status"] == "queued" and job["game_id"] == body["game_id"]
    assert job["user_id"] == user_id and job["rating_override"] == 1800


def test_invalid_pgn_is_rejected_without_queueing(client):
    r = client.post("/api/games/analyze/comprehensive", json={"pgn": "1. e4 e5 2. Qxf7 Kxf7 3. Zz9"})
    assert r.status_code == 400
    with engine.connect() as conn:
        assert conn.execute(text("select count(*) from analysis_jobs")).scalar_one() == 0


def test_fourth_active_analysis_is_rejected(client):
    for _ in range(settings.ANALYSIS_MAX_ACTIVE_JOBS_PER_USER):
        assert client.post("/api/games/analyze/comprehensive", json={"pgn": SHORT_GAME}).status_code == 200
    r = client.post("/api/games/analyze/comprehensive", json={"pgn": SHORT_GAME})
    assert r.status_code == 429
    assert "already have 3 analyses in progress" in r.json()["detail"]
    with engine.connect() as conn:  # the rejected request didn't leave a game behind
        assert conn.execute(text("select count(*) from games")).scalar_one() == 3


# --- progress stream ---------------------------------------------------------

def test_progress_stream_reports_done(client):
    body = client.post("/api/games/analyze/comprehensive", json={"pgn": SHORT_GAME}).json()
    queue = PostgresJobQueue(engine)
    job = queue.claim("w")
    queue.heartbeat(job.id, "w", 4, 15)
    queue.complete(job.id, "w", game_id=job.game_id, data={}, engine_data={}, classifier_version=1,
                   rating_override=None)
    events = read_events(client, body["progress_session_id"])
    assert events[-1]["status"] == "done" and events[-1]["completed"] is True
    assert events[-1]["current"] == events[-1]["total"] == 15


def test_progress_stream_reports_failure(client):
    body = client.post("/api/games/analyze/comprehensive", json={"pgn": SHORT_GAME}).json()
    queue = PostgresJobQueue(engine)
    for _ in range(3):
        job = queue.claim("w")
        queue.fail_attempt(job.id, "w", "engine crashed")
    event = read_events(client, body["progress_session_id"])[-1]
    assert event["status"] == "failed" and event["completed"] is False
    assert event["failure"] == "engine crashed"


def test_queued_event_includes_queue_position(client, user_id):
    other = make_user("other@x.com")
    queue = PostgresJobQueue(engine)
    from db.database import SessionLocal
    db = SessionLocal()
    queue.enqueue(db, make_game(other), other)  # someone else is first in line
    db.commit()
    db.close()
    body = client.post("/api/games/analyze/comprehensive", json={"pgn": SHORT_GAME}).json()
    status = queue.status(body["progress_session_id"])
    assert status["status"] == "queued" and status["queue_position"] == 2


def test_unknown_progress_session(client):
    assert read_events(client, "nope") == [{"error": "Session not found"}]


# --- opening a game ------------------------------------------------------------

def test_outdated_labels_are_recomputed_on_open(client, user_id):
    game = make_game(user_id, SHORT_GAME)
    engine_data = fake_engine_data()
    analysis_id = insert_analysis(game, {"type": "pgn_comprehensive", "positions": ["stale"]},
                                  engine_data, version=CLASSIFIER_VERSION - 1)
    r = client.get(f"/api/games/public/{game}").json()
    assert r["relabelled"] is True and r["outdated_format"] is False
    assert r["analysis"] == classify_game(engine_data)
    with engine.connect() as conn:
        version = conn.execute(text("select classifier_version from analyses where id = :i"),
                               {"i": analysis_id}).scalar_one()
    assert version == CLASSIFIER_VERSION
    assert client.get(f"/api/games/public/{game}").json()["relabelled"] is False  # only once


def test_old_format_analysis_is_flagged(client, user_id):
    game = make_game(user_id, SHORT_GAME)
    insert_analysis(game, {"type": "pgn_comprehensive", "positions": []})
    r = client.get(f"/api/games/public/{game}").json()
    assert r["outdated_format"] is True and r["relabelled"] is False


def test_latest_analysis_is_shown(client, user_id):
    game = make_game(user_id, SHORT_GAME)
    insert_analysis(game, {"type": "pgn_comprehensive", "positions": [], "marker": "old"})
    insert_analysis(game, {"type": "pgn_comprehensive", "positions": [], "marker": "new"})
    assert client.get(f"/api/games/public/{game}").json()["analysis"]["marker"] == "new"


def test_failed_job_is_reported_and_retry_queues_a_new_one(client, user_id):
    body = client.post("/api/games/analyze/comprehensive", json={"pgn": SHORT_GAME}).json()
    queue = PostgresJobQueue(engine)
    for _ in range(3):
        job = queue.claim("w")
        queue.fail_attempt(job.id, "w", "engine crashed")
    game = body["game_id"]
    shown = client.get(f"/api/games/public/{game}").json()["job"]
    assert shown["status"] == "failed" and shown["error"] == "engine crashed"

    retry = client.post(f"/api/games/{game}/analyze")
    assert retry.status_code == 200
    assert retry.json()["progress_session_id"] != body["progress_session_id"]
    assert client.get(f"/api/games/public/{game}").json()["job"]["status"] == "queued"


def test_retry_is_owner_only(client):
    stranger = make_user("stranger@x.com")
    game = make_game(stranger, SHORT_GAME)
    assert client.post(f"/api/games/{game}/analyze").status_code == 404


# --- /api/classify -------------------------------------------------------------

def test_classify_requires_auth():
    with TestClient(app) as c:
        assert c.post("/api/classify", json={"moves": []}).status_code in (401, 403)


def test_classify_moves_matches_full_game_labels(client):
    engine_data = fake_engine_data()
    game = classify_game(engine_data, 1700)
    positions = engine_data["positions"]
    moves = []
    for i in range(9, len(positions)):  # past the opening "book" window
        moves.append({
            "fen_before": positions[i - 1]["fen"],
            "move": positions[i]["uci_move"],
            "before": positions[i - 1]["engine"],
            "after": {"evaluation": positions[i]["engine"]["evaluation"]},
        })
    r = client.post("/api/classify", json={"moves": moves, "player_elo": 1700})
    assert r.status_code == 200, r.text
    labels = [res["classification"]["label"] for res in r.json()["results"]]
    # Opponent-error ("miss") context is only available in full-game mode; the
    # fake data never triggers it, so labels must match exactly.
    assert labels == [p["classification"]["label"] for p in game["positions"][9:]]


def test_classify_engine_data_returns_full_analysis(client):
    engine_data = fake_engine_data()
    r = client.post("/api/classify", json={"engine_data": engine_data})
    assert r.status_code == 200
    assert r.json()["analysis"] == classify_game(engine_data)
    assert r.json()["classifier_version"] == CLASSIFIER_VERSION


def test_classify_reports_illegal_moves_per_item(client):
    engine_data = fake_engine_data()
    p = engine_data["positions"]
    r = client.post("/api/classify", json={"moves": [{
        "fen_before": p[0]["fen"], "move": "e2e5",
        "before": p[0]["engine"], "after": {"evaluation": p[1]["engine"]["evaluation"]},
    }]})
    assert r.status_code == 200
    assert r.json()["results"][0]["classification"] is None
