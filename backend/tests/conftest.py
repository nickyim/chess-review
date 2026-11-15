import os
import sys
from urllib.parse import urlparse

# Make `import core...` / `import analysis...` work when running `pytest` from backend/
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# Settings are read once at import time, so everything below must be set
# before any app module is imported. Explicit env vars beat backend/.env.

# Tests that touch the database use a dedicated test DB, never the dev DB:
# they truncate tables. Override with TEST_DATABASE_URL (CI does).
TEST_DATABASE_URL = os.environ.get(
    "TEST_DATABASE_URL", "postgresql://chess:chess@localhost:5433/chess_review_test"
)
if not urlparse(TEST_DATABASE_URL).path.rstrip("/").endswith("_test"):
    raise RuntimeError(
        f"Refusing to run tests against {TEST_DATABASE_URL!r}: "
        "the database name must end in '_test' because tests wipe its tables."
    )
os.environ["DATABASE_URL"] = TEST_DATABASE_URL

os.environ["ENVIRONMENT"] = "development"
os.environ["COOKIE_SECURE"] = "false"  # TestClient talks plain http
os.environ["RATE_LIMIT_LOGIN_PER_MIN"] = "1000"
os.environ["RATE_LIMIT_REFRESH_PER_MIN"] = "1000"

# Settings requires these; use harmless dummies if no .env is present.
for key in ("GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET", "GOOGLE_OAUTH_REDIRECT_URI"):
    os.environ.setdefault(key, "test")
os.environ.setdefault("FRONTEND_REDIRECT_URL", "http://localhost:3000")
