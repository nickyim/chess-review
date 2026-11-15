import os
import sys

# Make `import core...` / `import analysis...` work when running `pytest` from backend/
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# Settings requires these; use harmless dummies if no .env is present.
for key in ("GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET", "GOOGLE_OAUTH_REDIRECT_URI", "FRONTEND_REDIRECT_URL"):
    os.environ.setdefault(key, "test")
