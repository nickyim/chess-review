"""
End-to-end OAuth login tests against a real Postgres, with Google mocked out.

Needs the test database (see conftest.py) migrated to head; the whole module
is skipped if it isn't reachable.
"""

from urllib.parse import parse_qs, urlparse

import pytest
from sqlalchemy import text

from db.database import engine

try:
    with engine.connect() as conn:
        conn.execute(text("select 1 from users limit 1"))
except Exception as exc:  # unreachable DB or migrations not applied
    pytest.skip(f"test database unavailable: {exc.__class__.__name__}", allow_module_level=True)

from fastapi.testclient import TestClient  # noqa: E402

from core import oauth  # noqa: E402
from core.oauth import OAuthError, OAuthProfile  # noqa: E402
from main import app  # noqa: E402

PROFILES = {
    "good": OAuthProfile("google", "sub-123", "alice@example.com", True, "Alice"),
    "unverified": OAuthProfile("google", "sub-999", "bob@example.com", False, "Bob"),
    "same-email": OAuthProfile("google", "sub-OTHER", "alice@example.com", True, "Imposter"),
}


def fake_fetch_profile(code):
    if code == "provider-error":
        raise OAuthError("simulated provider failure")
    return PROFILES[code]


@pytest.fixture(autouse=True)
def clean_db():
    with engine.begin() as conn:
        conn.execute(text(
            "truncate users, games, analyses, device_sessions, "
            "refresh_token_families, auth_identities restart identity cascade"
        ))
    yield


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(oauth.PROVIDERS["google"], "fetch_profile", fake_fetch_profile)
    with TestClient(app, base_url="http://127.0.0.1:8000", follow_redirects=False) as c:
        yield c


def start(client):
    r = client.get("/api/auth/google")
    assert r.status_code == 302
    return parse_qs(urlparse(r.headers["location"]).query)["state"][0]


def login(client, code, tamper_state=False):
    client.cookies.clear()
    state = start(client)
    return client.get(
        "/api/auth/google/callback",
        params={"code": code, "state": ("x" + state) if tamper_state else state},
    )


def redirect_target(response):
    loc = urlparse(response.headers["location"])
    return loc.path or "/", parse_qs(loc.query)


def count(table):
    with engine.connect() as conn:
        return conn.execute(text(f"select count(*) from {table}")).scalar()


def test_start_redirects_to_google_with_state_cookie(client):
    r = client.get("/api/auth/google")
    assert r.status_code == 302
    assert r.headers["location"].startswith("https://accounts.google.com/")
    assert parse_qs(urlparse(r.headers["location"]).query)["state"][0]
    assert "oauth_state=" in r.headers["set-cookie"]


def test_successful_login_creates_user_session_and_refresh_works(client):
    r = login(client, "good")
    assert r.status_code == 302
    path, query = redirect_target(r)
    assert path == "/"
    token = query["access_token"][0]
    assert "refresh_token=" in r.headers["set-cookie"]
    assert count("users") == 1 and count("auth_identities") == 1

    assert client.get("/api/games", headers={"Authorization": f"Bearer {token}"}).status_code == 200
    assert client.get("/api/games").status_code == 401

    refreshed = client.post("/api/auth/refresh")
    assert refreshed.status_code == 200, refreshed.text
    assert refreshed.json()["access_token"]


def test_repeat_login_reuses_same_user(client):
    login(client, "good")
    login(client, "good")
    assert count("users") == 1
    assert count("auth_identities") == 1


@pytest.mark.parametrize(
    "code, tamper, expected_error",
    [
        ("good", True, "oauth_state"),
        ("unverified", False, "email_unverified"),
        ("provider-error", False, "oauth_failed"),
    ],
)
def test_failed_logins_redirect_to_auth_page_with_error(client, code, tamper, expected_error):
    r = login(client, code, tamper_state=tamper)
    path, query = redirect_target(r)
    assert path == "/auth"
    assert query["error"] == [expected_error]
    assert count("users") == 0


def test_same_email_from_different_identity_is_not_linked(client):
    login(client, "good")
    r = login(client, "same-email")
    path, query = redirect_target(r)
    assert (path, query["error"]) == ("/auth", ["account_exists"])
    assert count("users") == 1 and count("auth_identities") == 1


def test_cancelled_consent(client):
    r = client.get("/api/auth/google/callback", params={"error": "access_denied"})
    path, query = redirect_target(r)
    assert (path, query["error"]) == ("/auth", ["oauth_cancelled"])


@pytest.mark.parametrize("path", ["/api/auth/login", "/api/auth/register", "/api/auth/register-legacy"])
def test_password_less_endpoints_are_gone(client, path):
    assert client.post(path, json={"email": "x@y.com", "name": "x"}).status_code == 404
