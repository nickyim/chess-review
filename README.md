# Chess Review

A chess game analyzer. Paste a PGN or a Chess.com game, and Stockfish analyzes every position and labels each move (brilliant, great, best, mistake, blunder and so on) in the style of Chess.com's game review. You can then step through the game on a board with the labels, best-move hints and accuracy stats.

![Analysis board](docs/analysis.png)

## Features

- Chess.com-style move classification, with thresholds adjusted for player rating
- Detects brilliant sacrifices, missed opportunities and opening theory
- Import games by PGN, FEN or Chess.com link
- Live progress while a game is analyzed, including your place in the queue
- Google sign-in with JWT sessions and per-user game history

## Stack

Next.js 15, Redux Toolkit and TypeScript on the frontend. FastAPI and SQLAlchemy on the backend, with PostgreSQL and Alembic migrations. Stockfish 15+ for analysis. Server-sent events for progress.

## Run it locally

You need Python 3.12+, Node 20+, Docker (for Postgres), a Stockfish binary and Google OAuth credentials.

```bash
git clone https://github.com/nickyim/chess-review.git
cd chess-review
make install
cp backend/.env.example backend/.env       # add your Google client ID and secret
cp frontend/env.frontend frontend/.env.local
```

Download Stockfish from [stockfishchess.org](https://stockfishchess.org/download/), rename it `stockfish` and put it at `backend/engine/bin/stockfish`. It's gitignored, so every machine needs its own copy.

Create a Google OAuth client (Web application) with the redirect URI `http://127.0.0.1:8000/api/auth/google/callback`, and put its ID and secret in `backend/.env`.

```bash
make dev
```

This starts Postgres, runs migrations, and launches the API (http://127.0.0.1:8000), one analysis worker and the frontend (http://localhost:3000). `make help` lists the other commands, such as `make test`, `make db-reset` and `make worker` (an extra worker analyzes more games in parallel).

## How analysis works

Analysis runs in separate worker processes, not in the API:

1. `POST /api/games/analyze/comprehensive` validates the PGN, saves the game and a job row in one transaction, and returns right away. Each user can have at most 3 active analyses.
2. A worker claims the next job with `SELECT … FOR UPDATE SKIP LOCKED`, favoring jobs a user is waiting on and users with nothing running.
3. The worker runs Stockfish on every position and renews a lease as it goes. A worker that goes silent for 60 seconds loses the job to the queue, and after 3 failed attempts the UI offers a retry.
4. Raw engine output is stored per move. Move labels are computed from it without the engine, so classification changes can re-label old games without re-analyzing them.
5. `GET /api/games/progress/{id}` streams progress over SSE straight from the job table, so it works with any number of API processes and workers.

Single-move analysis while you explore the board is a direct API call, since it's one position and needs a fast response.

## Auth

Google OAuth 2.0 is the only login for now. Identities are stored as `(provider, subject)`, so adding another provider means adding it in `backend/core/oauth.py`. Sessions use short-lived JWT access tokens (12 minutes) and refresh tokens (21 days) in HTTP-only cookies, with a per-device session list and a 15-minute idle timeout. Game endpoints require login and check ownership.

## Production

Set these in `backend/.env`. The app refuses to start in production if the secrets are still development defaults or `COOKIE_SECURE` is false.

```env
DATABASE_URL=postgresql://user:password@host:5432/chess_review
SECRET_KEY=...
CSRF_SECRET=...
JWT_SIGNING_KEY=...
GOOGLE_CLIENT_ID=...
GOOGLE_CLIENT_SECRET=...
GOOGLE_OAUTH_REDIRECT_URI=https://api.yourdomain.com/api/auth/google/callback
COOKIE_SECURE=true
CORS_ALLOWED_ORIGINS=https://yourdomain.com
ALLOWED_HOSTS=api.yourdomain.com
ENVIRONMENT=production
```

Stockfish, job queue and rate limit settings (pool size, node budget, attempts, per-minute limits) are all environment variables too. See `backend/core/config.py` for the full list and defaults.

Run `alembic upgrade head` from `backend/` against your production database, and start workers with `python -m worker`. Each worker needs the Stockfish binary. Put the API behind an HTTPS reverse proxy.

## Tests

```bash
make test
```

## License

GPL-3.0. See [LICENSE](LICENSE).
