# ♟️ Chess Review

A sophisticated chess analysis platform that provides comprehensive game evaluation with Chess.com-style move classification, real-time progress tracking, and interactive analysis tools. Built with modern web technologies and powered by Stockfish engine.

## ✨ Key Features

### 🎯 Chess.com V2 Analysis System
- **Move Classification**: Brilliant, great, excellent, good, inaccuracy, mistake, blunder, miss
- **Expected Points Model**: Rating-adjusted evaluation thresholds 
- **Opponent Error Detection**: Identifies missed opportunities and defensive errors
- **Material Sacrifice Analysis**: Recognizes brilliant sacrificial plays
- **Opening Book Integration**: Comprehensive opening classification

### 📊 Real-time Progress Tracking
- **Live Analysis Updates**: Server-sent events for real-time progress
- **Interactive Progress Bar**: Visual feedback during game analysis
- **Background Processing**: Non-blocking analysis with proper resource management
- **Auto-refresh**: Seamless UI updates upon completion

### 🎨 Interactive Analysis Interface
- **Move-by-move Navigation**: Explore games with visual board representation
- **Classification Highlighting**: Color-coded squares showing move quality
- **Best Move Hints**: See engine recommendations with evaluation
- **Board Orientation**: Player perspective controls
- **Analysis Statistics**: Comprehensive accuracy metrics

### 🔐 Advanced Authentication
- **Google OAuth Integration**: Seamless social login
- **JWT with Refresh Tokens**: Secure session management
- **Multi-device Sessions**: Device tracking and management
- **Auto-refresh**: Proactive token renewal
- **Multi-tab Synchronization**: Consistent auth state across tabs

### 🎮 Game Input Flexibility
- **PGN Upload**: Standard chess notation support
- **FEN Positions**: Analyze specific board positions
- **Chess.com Integration**: Direct game link analysis
- **Bulk Processing**: Multiple game analysis support

---

## 🛠 Tech Stack

- **Frontend**: Next.js 15 + Redux Toolkit + TypeScript
- **Backend**: FastAPI (Python) + SQLAlchemy
- **Authentication**: JWT + Google OAuth 2.0
- **Database**: PostgreSQL with Alembic migrations
- **Chess Engine**: [Stockfish](https://stockfishchess.org/) 15+ 
- **Real-time**: Server-Sent Events (SSE)
- **UI/UX**: Tailwind CSS + Responsive Design

---

## 🚀 Getting Started

### 1. Clone the Repository

```bash
git clone https://github.com/nickyim/chess-review.git
cd chess-review
```

---

### 2. Prerequisites

- Python 3.12+, Node.js 20+
- [Docker Desktop](https://www.docker.com/products/docker-desktop/) (runs the local Postgres)
- A Stockfish binary (see step 4)
- Google OAuth credentials (see step 5)

### 3. Install and configure

```bash
make install                              # creates .venv, installs backend + frontend deps
cp backend/.env.example backend/.env      # then fill in the Google values
cp frontend/env.frontend frontend/.env.local
```

### 4. Stockfish

Download the binary for your platform from [stockfishchess.org/download](https://stockfishchess.org/download/),
rename it to `stockfish`, and put it at `backend/engine/bin/stockfish`:

```bash
chmod +x backend/engine/bin/stockfish
.venv/bin/python backend/test_stockfish.py   # should print "Stockfish is running!"
```

> The binary is **gitignored**, so every machine (and Docker image build) needs its own copy.
> The path is fixed; it is not read from an environment variable.

### 5. Google sign-in

Login is Google-only for now. In [Google Cloud Console](https://console.cloud.google.com/apis/credentials),
create an OAuth client (type: Web application) and add this **Authorized redirect URI**:

```
http://127.0.0.1:8000/api/auth/google/callback
```

Put the client ID and secret in `backend/.env` (`GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`).

### 6. Run it

```bash
make dev
```

This starts Postgres (Docker, host port 5433), applies migrations, and runs the API at
`http://127.0.0.1:8000`, one analysis worker, and the frontend at `http://localhost:3000`.
Ctrl-C stops all of them.

Other commands (`make help` lists them all):

| Command | What it does |
|---|---|
| `make db-reset` | Wipe the local database and rebuild it from migrations |
| `make db-shell` | Open `psql` on the local database |
| `make backup` | Dump the local database to `backups/` |
| `make test` | Run backend tests |
| `make api` / `make web` | Start only one side |
| `make worker` | Start an extra analysis worker (more workers = more games in parallel) |

### Database

Local development uses the Postgres container in `docker-compose.yml`. The schema lives in
Alembic migrations (`backend/alembic/versions/`). After changing `backend/db/models.py`:

```bash
cd backend && ../.venv/bin/alembic revision --autogenerate -m "describe change"
make migrate
```

For hosting, point `DATABASE_URL` at any managed Postgres (e.g. Neon) and run
`alembic upgrade head` against it.

---

## 🔐 Advanced Authentication System

The application features a comprehensive authentication system with multiple login options:

### Authentication Methods
- **Google OAuth 2.0**: The only sign-in method for now (with `state` CSRF protection and verified-email check)
- **Extensible providers**: Logins are stored as `(provider, subject)` identities in `auth_identities`,
  so adding GitHub, Apple, or passwords later means adding a provider in `backend/core/oauth.py`.
  Accounts are never linked by email alone.
- **JWT Security**: Access tokens (12 minutes) + refresh tokens (21 days)

### Security Features
- **HTTP-only Cookies**: Secure refresh token storage
- **Automatic Token Refresh**: Proactive renewal before expiry
- **Device Session Management**: Track and revoke active sessions
- **Idle Timeout Protection**: 15-minute inactivity timeout with warnings
- **Multi-tab Synchronization**: Consistent auth state across browser tabs
- **CORS Protection**: Configurable origin validation

---

## 🎯 Analysis Engine Deep Dive

### Chess.com V2 Classification System

The analysis engine implements a sophisticated move evaluation system inspired by Chess.com's classification:

#### Move Categories
- **🔥 Brilliant**: Exceptional moves with material sacrifice or complex tactics
- **⭐ Great**: Strong moves that significantly improve position
- **✅ Excellent**: Very good moves with clear advantages
- **👍 Good**: Solid moves that maintain or slightly improve position
- **❓ Inaccuracy**: Minor positional or tactical oversights (±0.5 to ±1.0)
- **❌ Mistake**: Clear errors affecting game evaluation (±1.0 to ±2.0)
- **💥 Blunder**: Major mistakes causing significant disadvantage (±2.0+)
- **👻 Miss**: Missed tactical opportunities or defensive resources

#### Advanced Features
- **Rating-Adjusted Thresholds**: Evaluation criteria adapt to player strength
- **Material Sacrifice Detection**: Recognizes brilliant tactical sacrifices
- **Opponent Error Recognition**: Identifies missed opportunities and defensive lapses
- **Opening Book Integration**: Professional opening classification and theory
- **Expected Points Model**: Statistical evaluation based on position value

### Analysis Pipeline (job queue)

Full-game analysis runs in separate **worker processes**, not in the API:

1. **Enqueue** — `POST /api/games/analyze/comprehensive` validates the PGN, saves the game
   and an `analysis_jobs` row in one transaction, and returns immediately with a
   `progress_session_id`. Each user can have at most 3 active analyses.
2. **Claim** — a worker (`python -m worker`) claims the next job with
   `SELECT … FOR UPDATE SKIP LOCKED`: user-waiting jobs before background ones, users with
   nothing running before users who already have a job running, then oldest first.
3. **Engine phase** — the worker runs Stockfish (MultiPV 2, node budget per position) on
   every position, renewing its lease every ~10 s. A job whose worker goes silent for
   60 s is re-queued; each attempt is capped at 5 minutes; after 3 attempts the job fails
   and the UI offers **Retry**.
4. **Store** — raw per-ply engine output goes to `analyses.engine_data`; labels computed
   from it go to `analyses.data`, stamped with `classifier_version`. Saving is idempotent
   (one analysis per job).
5. **Progress** — `GET /api/games/progress/{id}` (SSE) reads job state from the database,
   so it works with any number of API processes and workers. Queued jobs report their
   position in line.
6. **Labelling** — `analysis/labelling.py` turns stored engine output + ratings into labels
   with no engine. When `CLASSIFIER_VERSION` is bumped, games are re-labelled from stored
   engine data the next time they're opened. `POST /api/classify` exposes the same
   function for clients that run their own engine (browser, mobile).

Single-move analysis (`/api/games/analyze/move`, used while exploring moves on the board)
stays a direct API call: it's one position and needs a fast response.

---

## 📁 Architecture Overview

```
chess-review/
├── backend/                     # FastAPI backend server
│   ├── api/routes/             # RESTful API endpoints
│   │   ├── auth.py            # Authentication (JWT + Google OAuth)
│   │   ├── games.py           # Game management and analysis
│   │   ├── progress.py        # Real-time progress tracking
│   │   └── users.py           # User profile management
│   ├── core/                   # Core business logic
│   │   ├── auth.py            # JWT token management
│   │   ├── config.py          # Application configuration
│   │   └── progress.py        # Progress tracking system
│   ├── analysis/               # Chess analysis engine
│   │   ├── classifier.py      # Chess.com V2 move classification
│   │   └── run.py             # Analysis pipeline orchestration
│   ├── db/                     # Database layer
│   │   ├── models.py          # SQLAlchemy ORM models
│   │   ├── crud.py            # Database operations
│   │   └── database.py        # Database connection setup
│   ├── engine/                 # Stockfish integration
│   │   ├── stockfish_runner.py # Engine communication
│   │   └── bin/               # Stockfish binaries
│   └── main.py                # FastAPI application entry point
├── frontend/                   # Next.js 15 application
│   ├── app/                    # App Router pages and layouts
│   │   ├── auth/              # Authentication pages
│   │   ├── games/             # Game analysis interface
│   │   └── layout.tsx         # Root layout with providers
│   ├── components/             # React components
│   │   ├── chess/             # Chess-specific UI components
│   │   │   └── ComprehensiveAnalysis.tsx # Interactive analysis board
│   │   ├── AuthProvider.tsx   # Authentication context
│   │   ├── GameInput.tsx      # Game submission with progress
│   │   ├── GameHistory.tsx    # Analysis history display
│   │   └── Navbar.tsx         # Navigation with auth status
│   ├── lib/                    # Utilities and state management
│   │   ├── api.ts             # API client with auth interceptors
│   │   ├── store.ts           # Redux Toolkit configuration
│   │   └── slices/            # Redux state slices
│   └── types/                  # TypeScript type definitions
└── Dockerfile.backend          # Backend container image
```

### Key Component Interactions

1. **Authentication Flow**: Google OAuth → JWT tokens → HTTP-only cookies → API authorization
2. **Analysis Pipeline**: Game input → Stockfish evaluation → Move classification → Progress tracking → Interactive results
3. **Real-time Updates**: Server-sent events → Frontend progress bar → Auto-refresh on completion
4. **State Management**: Redux Toolkit → API state → Component updates → Persistent sessions

---

## 🧪 Testing & Development

### Backend Testing
```bash
cd backend
pip install -r requirements-dev.txt
python -m pytest tests/ -v
python test_stockfish.py  # Verify Stockfish integration
```

### Frontend Testing
```bash
cd frontend
npm test
npm run lint
npm run type-check
```

### Development Tools
- **Hot Reload**: Both frontend and backend support live reloading
- **API Documentation**: Automatic OpenAPI/Swagger docs at `/docs`
- **Database Migrations**: Alembic for schema version control
- **Code Quality**: ESLint, Prettier, mypy for consistent code style

---

## 🚀 Production Deployment

### Environment Configuration

**Backend (.env):**
```env
# Database
DATABASE_URL=postgresql://user:password@host:5432/chess_review

# JWT Authentication
JWT_SIGNING_KEY=your-super-secret-jwt-key-256-bits
JWT_ACCESS_TOKEN_EXPIRE_MINUTES=12
JWT_REFRESH_TOKEN_EXPIRE_DAYS=21

# Google OAuth (optional)
GOOGLE_CLIENT_ID=your-google-client-id
GOOGLE_CLIENT_SECRET=your-google-client-secret
GOOGLE_OAUTH_REDIRECT_URI=https://api.yourdomain.com/api/auth/google/callback

# Security
COOKIE_SECURE=true
CORS_ALLOWED_ORIGINS=https://yourdomain.com,https://www.yourdomain.com
ENVIRONMENT=production

# Hosts the API will answer to in production (Host header, comma-separated)
ALLOWED_HOSTS=api.yourdomain.com

# Stockfish engine pool (per API process and per worker process)
STOCKFISH_POOL_SIZE=2                    # max concurrent Stockfish processes per process; keep ≤ performance cores − 1
STOCKFISH_NODES=1000000                  # node budget per position (0 = use STOCKFISH_DEPTH)
STOCKFISH_DEPTH=20                       # fallback search depth when STOCKFISH_NODES=0
STOCKFISH_ACQUIRE_TIMEOUT_SECONDS=30     # wait for a free engine before returning 503

# Analysis job queue / workers
ANALYSIS_MAX_ACTIVE_JOBS_PER_USER=3      # queued + running analyses per user
ANALYSIS_MAX_ATTEMPTS=3                  # attempts before a job is marked failed
WORKER_LEASE_SECONDS=60                  # silent worker -> job re-queued after this
WORKER_HEARTBEAT_SECONDS=10              # lease renewal interval
WORKER_ATTEMPT_TIMEOUT_SECONDS=300       # per-attempt cap

# Rate limits (per minute)
RATE_LIMIT_BACKEND=postgres              # postgres (shared across processes) | memory (single process)
RATE_LIMIT_MOVE_ANALYSIS_PER_MIN=30      # per user, single-move analysis
RATE_LIMIT_GAME_ANALYSIS_PER_MIN=5       # per user, full game analysis
RATE_LIMIT_CLASSIFY_PER_MIN=120          # per user, /api/classify
RATE_LIMIT_LOGIN_PER_MIN=5               # per IP, login/register
RATE_LIMIT_REFRESH_PER_MIN=10            # per IP, token refresh
```

In production the app refuses to start if `SECRET_KEY`, `CSRF_SECRET` or
`JWT_SIGNING_KEY` still have their development defaults, or if `COOKIE_SECURE` is false.
Rate limits and job state live in Postgres, so you can run several API processes and
any number of workers (`python -m worker` from `backend/`, each needs the Stockfish
binary). The queue sits behind a small interface (`backend/jobs/queue.py`) so it can move
to Redis later if volume requires it.

**Frontend (.env.local):**
```env
NEXT_PUBLIC_API_BASE_URL=https://api.yourdomain.com
NEXT_PUBLIC_APP_URL=https://yourdomain.com
NEXT_PUBLIC_ENV=production
NEXT_PUBLIC_GOOGLE_CLIENT_ID=your-google-client-id
```

### Database Migration

```bash
# Against the production DATABASE_URL
cd backend && alembic upgrade head
```

### SSL/HTTPS Setup
Configure a reverse proxy (nginx/traefik) with SSL certificates for secure authentication cookies,
and set `COOKIE_SECURE=true`.

### Performance Optimization

- **Database Indexing**: Optimized queries for game lookups and user sessions
- **Caching**: Redis integration for session storage and analysis results
- **CDN Integration**: Static assets served via CDN for global performance
- **Background Processing**: Async analysis prevents UI blocking
- **Connection Pooling**: Efficient database connection management

---

## 📈 Advanced Features

### Progress Tracking System
- **Server-Sent Events**: Real-time progress read from the job table
- **Background Processing**: Separate worker processes; API restarts don't lose jobs
- **Queue visibility**: "Queued — position N in line" when waiting more than ~3 s
- **Error Handling**: Automatic retries (3 attempts), then "Analysis failed" with Retry

### Analysis Customization
- **Engine Settings**: Configurable Stockfish depth and time limits
- **Classification Tuning**: Adjustable thresholds for move quality
- **Opening Book**: Comprehensive opening theory integration
- **Export Options**: PGN export with annotations and analysis

### User Experience
- **Responsive Design**: Mobile-first approach with touch-friendly controls
- **Dark/Light Theme**: System preference detection and manual toggle
- **Keyboard Shortcuts**: Power user navigation and controls
- **Accessibility**: WCAG 2.1 compliance with screen reader support

---

## 🤝 Contributing

1. **Fork the repository**
2. **Create feature branch**: `git checkout -b feature/amazing-feature`
3. **Follow code style**: Run linters and tests before committing
4. **Commit changes**: `git commit -m 'Add amazing feature'`
5. **Push to branch**: `git push origin feature/amazing-feature`
6. **Open Pull Request**: Describe changes and include tests

### Development Guidelines
- **Code Quality**: Maintain test coverage above 80%
- **Documentation**: Update README and inline docs for new features
- **Performance**: Profile analysis performance for large games
- **Security**: Follow OWASP guidelines for authentication and data handling

---

## 📋 License

This project is licensed under the GNU GENERAL PUBLIC LICENSE - see the [LICENSE](LICENSE) file for details.

---

## 🙏 Acknowledgments

- **Stockfish Team**: For the powerful open-source chess engine
- **Chess.com**: Inspiration for the move classification system
- **Lichess**: Reference for PGN parsing and game analysis
- **Python Chess Library**: Excellent chess programming foundation

---

## 📚 Documentation

- [JWT Authentication Usage Guide](JWT_AUTH_USAGE.md)
- [Database Setup Guide](backend/DATABASE_SETUP.md)
- [API Documentation](http://localhost:8000/docs) (when running)
