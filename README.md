# ♟️ Chess Review

Chess Review is a full-stack web app for uploading, analyzing, and storing chess games. Users can submit games via PGN, FEN, or Chess.com links and receive analysis using the Stockfish engine.

---

## 🛠 Tech Stack

- **Frontend**: Next.js  
- **Backend**: FastAPI (Python)  
- **Auth**: NextAuth.js + JWT  
- **Database**: Supabase (PostgreSQL + RLS)  
- **Chess Engine**: [Stockfish](https://stockfishchess.org/)  
- **ORM**: SQLAlchemy

---

## 🚀 Getting Started

### 1. Clone the Repository

```bash
git clone https://github.com/nickyim/chess-review.git
cd chess-review
```

---

### 2. Backend Setup (FastAPI)

#### Create Virtual Environment

```bash
cd backend
python3 -m venv venv
source venv/bin/activate
```

#### Install Dependencies

```bash
pip install -r requirements.txt
```

#### Stockfish Setup (macOS Apple Silicon)

1. Download Stockfish for Apple Silicon from:  
   [https://stockfishchess.org/download/](https://stockfishchess.org/download/)

2. Extract and rename the binary to `stockfish`

3. Move it to:

```
backend/engine/bin/stockfish
```

4. Make it executable:

```bash
chmod +x backend/engine/bin/stockfish
```

5. Test it:

```bash
python backend/test_stockfish.py
```

You should see ✅ "Stockfish is running!"

#### Start FastAPI

```bash
uvicorn main:app --reload
```

Runs at `http://localhost:8000`

---

### 3. Frontend Setup (Next.js)

```bash
cd frontend
npm install
npm run dev
```

Runs at `http://localhost:3000`

---

## 🔐 Supabase Notes

- Supabase is used for authentication and database storage.
- RLS (Row Level Security) can be left **off during development**
- When deploying to production:
  - Enable RLS
  - Use `auth.uid()` to enforce per-user row access

---

## 📦 Project Structure (Backend)

```
backend/
├── api/              # FastAPI route handlers
│   ├── routes/
│   │   ├── auth.py
│   │   └── game.py
├── core/             # JWT auth utils
├── db/               # Models and session logic
├── engine/           # Stockfish binary + test runner
├── analysis/         # Game analysis logic
```

---

## 🧪 API Endpoints

| Endpoint                | Method | Description                     |
|-------------------------|--------|---------------------------------|
| `/api/auth/register` | POST   | Register user           |
| `/api/auth/me`          | GET    | Get authenticated user info     |
| `/api/games/analyze`          | POST   | Upload & analyze chess game     |
| `/api/games/public/{game_id}`            | GET    | Get user’s public game history         |

All routes use **JWT Bearer Auth** via `Authorization: Bearer <token>` header.

All routes use **JWT Bearer Auth** via `Authorization: Bearer <token>` header.

---

## ✅ To-Do

- [ ] Add PGN viewer in frontend  
- [ ] Support for batch analysis  
- [ ] Social sharing features

---

## 📄 License

MIT
