"""Issue #12: games, analyses and progress streams are owner-only.

Other users' games and jobs must be indistinguishable from missing ones (404),
requests without a token get 401, and the re-label write on open only happens
for the owner."""

from types import SimpleNamespace

import pytest
from sqlalchemy import bindparam, text
from sqlalchemy.dialects.postgresql import JSONB

from tests.dbutil import SHORT_GAME, fake_engine_data, make_game, make_user, require_db, truncate_all

require_db()

from fastapi.testclient import TestClient  # noqa: E402

from analysis.labelling import CLASSIFIER_VERSION  # noqa: E402
from core.auth import get_current_user  # noqa: E402
from db.database import engine  # noqa: E402
from main import app  # noqa: E402


@pytest.fixture(autouse=True)
def clean():
    truncate_all()
    yield
    app.dependency_overrides.clear()


def client_as(user_id):
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id=user_id, email=f"u{user_id}@x.com")
    return TestClient(app)


def anonymous_client():
    app.dependency_overrides.clear()
    return TestClient(app)


def insert_analysis(game_id, data, engine_data=None, version=None):
    stmt = text(
        "insert into analyses (game_id, data, engine_data, classifier_version) "
        "values (:g, :d, :e, :v) returning id"
    ).bindparams(bindparam("d", type_=JSONB), bindparam("e", type_=JSONB))
    with engine.begin() as conn:
        return conn.execute(stmt, {"g": game_id, "d": data, "e": engine_data, "v": version}).scalar_one()


def classifier_version(analysis_id):
    with engine.connect() as conn:
        return conn.execute(text("select classifier_version from analyses where id = :i"),
                            {"i": analysis_id}).scalar_one()


@pytest.fixture
def owner():
    return make_user("owner@x.com")


@pytest.fixture
def stranger():
    return make_user("stranger@x.com")


@pytest.fixture
def game_with_analysis(owner):
    game = make_game(owner, SHORT_GAME)
    insert_analysis(game, {"type": "pgn_comprehensive", "positions": [], "marker": "mine"})
    return game


# --- GET /api/games/{id} ---------------------------------------------------------

def test_owner_gets_game_with_analysis(owner, game_with_analysis):
    with client_as(owner) as c:
        r = c.get(f"/api/games/{game_with_analysis}")
    assert r.status_code == 200
    body = r.json()
    assert body["id"] == game_with_analysis and body["pgn"] == SHORT_GAME
    assert body["analysis"]["marker"] == "mine"


def test_other_users_game_is_404(stranger, game_with_analysis):
    with client_as(stranger) as c:
        r = c.get(f"/api/games/{game_with_analysis}")
    assert r.status_code == 404
    assert "marker" not in r.text and SHORT_GAME not in r.text


def test_other_users_game_looks_like_a_missing_game(stranger, game_with_analysis):
    with client_as(stranger) as c:
        theirs = c.get(f"/api/games/{game_with_analysis}")
        missing = c.get("/api/games/999999")
    assert theirs.status_code == missing.status_code == 404
    assert theirs.json() == missing.json()


def test_no_token_is_401(game_with_analysis):
    with anonymous_client() as c:
        assert c.get(f"/api/games/{game_with_analysis}").status_code == 401


def test_public_route_is_gone(game_with_analysis):
    with anonymous_client() as c:
        assert c.get(f"/api/games/public/{game_with_analysis}").status_code == 404


def test_relabel_write_only_happens_for_owner(owner, stranger):
    game = make_game(owner, SHORT_GAME)
    analysis_id = insert_analysis(game, {"type": "pgn_comprehensive", "positions": ["stale"]},
                                  fake_engine_data(), version=CLASSIFIER_VERSION - 1)

    with client_as(stranger) as c:
        assert c.get(f"/api/games/{game}").status_code == 404
    with anonymous_client() as c:
        assert c.get(f"/api/games/{game}").status_code == 401
    assert classifier_version(analysis_id) == CLASSIFIER_VERSION - 1  # untouched

    with client_as(owner) as c:
        assert c.get(f"/api/games/{game}").json()["relabelled"] is True
    assert classifier_version(analysis_id) == CLASSIFIER_VERSION


# --- progress stream -------------------------------------------------------------

def _queue_job(owner_id):
    with client_as(owner_id) as c:
        return c.post("/api/games/analyze/comprehensive", json={"pgn": SHORT_GAME}).json()["progress_session_id"]


def test_owner_can_stream_progress(owner):
    session_id = _queue_job(owner)
    # A terminal job makes the stream send one event and close (a queued job
    # would keep the stream open until something changed it).
    with engine.begin() as conn:
        conn.execute(text("update analysis_jobs set status = 'failed', error = 'boom' where public_id = :p"),
                     {"p": session_id})
    with client_as(owner) as c:
        with c.stream("GET", f"/api/games/progress/{session_id}") as r:
            assert r.status_code == 200
            events = [line for line in r.iter_lines() if line.startswith("data: ")]
    assert len(events) == 1 and '"status": "failed"' in events[0]


def test_other_users_progress_stream_is_404(owner, stranger):
    session_id = _queue_job(owner)
    with client_as(stranger) as c:
        assert c.get(f"/api/games/progress/{session_id}").status_code == 404


def test_progress_stream_requires_token(owner):
    session_id = _queue_job(owner)
    with anonymous_client() as c:
        assert c.get(f"/api/games/progress/{session_id}").status_code == 401


# --- removed unauthenticated user creation ----------------------------------------

def test_unauthenticated_user_creation_is_gone():
    with anonymous_client() as c:
        r = c.post("/api/users", json={"email": "victim@x.com", "name": "x"})
    assert r.status_code in (404, 405)
    with engine.connect() as conn:
        assert conn.execute(text("select count(*) from users where email = 'victim@x.com'")).scalar_one() == 0
