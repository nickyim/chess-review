# ♟️ Chess Review

Chess Review is a full-stack web app for uploading, analyzing, and storing chess games. Users can submit games via PGN, FEN, or Chess.com links and receive analysis using the Stockfish engine.

---

## 🛠 Tech Stack

- **Frontend**: Next.js 15 + Redux Toolkit
- **Backend**: FastAPI (Python)  
- **Auth**: Custom JWT with refresh tokens
- **Database**: PostgreSQL with SQLAlchemy
- **Chess Engine**: [Stockfish](https://stockfishchess.org/)  
- **ORM**: SQLAlchemy + Alembic

---

## 🚀 Getting Started

### 1. Clone the Repository

```bash
git clone https://github.com/nickyim/chess-review.git
cd chess-review
```

---

### 2. Quick Setup

Run the quick start script to set up both backend and frontend:

```bash
python quick_start.py
```

This will:
- Install dependencies for both backend and frontend
- Create environment files from templates
- Provide instructions for database setup

---

### 3. Manual Setup

#### Backend Setup (FastAPI)

1. **Create Virtual Environment**
```bash
cd backend
python3 -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate
```

2. **Install Dependencies**
```bash
pip install -r requirements.txt
```

3. **Set up Environment**
```bash
# Copy the environment template
cp env.backend .env
# Edit .env with your database URL and other settings
```

4. **Database Setup**
```bash
# Create database migrations
alembic revision --autogenerate -m "Initial migration"
alembic upgrade head
```

5. **Stockfish Setup (macOS Apple Silicon)**

   a. Download Stockfish for Apple Silicon from:  
      [https://stockfishchess.org/download/](https://stockfishchess.org/download/)

   b. Extract and rename the binary to `stockfish`

   c. Move it to:
   ```
   backend/engine/bin/stockfish
   ```

   d. Make it executable:
   ```bash
   chmod +x backend/engine/bin/stockfish
   ```

   e. Test it:
   ```bash
   python backend/test_stockfish.py
   ```

   You should see ✅ "Stockfish is running!"

6. **Start FastAPI**
```bash
uvicorn main:app --reload
```

Runs at `http://localhost:8000`

#### Frontend Setup (Next.js)

1. **Install Dependencies**
```bash
cd frontend
npm install
```

2. **Set up Environment**
```bash
# Copy the environment template
cp env.frontend .env.local
# Edit .env.local with your settings
```

3. **Start Development Server**
```bash
npm run dev
```

Runs at `http://localhost:3000`

---

## 🔐 Authentication System

The app uses a custom JWT-based authentication system with:

- **Access Tokens**: Short-lived (12 minutes) for API requests
- **Refresh Tokens**: Long-lived (21 days) stored in HTTP-only cookies
- **Automatic Refresh**: Proactive token refresh before expiry
- **Idle Timeout**: 15-minute idle timeout with warning modal
- **Multi-tab Sync**: Authentication state synchronized across browser tabs
- **Device Management**: Users can view and revoke active sessions

---

## 📁 Project Structure

```
chess-review/
├── backend/                 # FastAPI backend
│   ├── api/routes/         # API endpoints
│   ├── core/              # Configuration and auth
│   ├── db/                # Database models and CRUD
│   ├── engine/            # Stockfish integration
│   └── main.py            # FastAPI app entry point
├── frontend/              # Next.js frontend
│   ├── app/               # App Router pages
│   ├── components/        # React components
│   ├── lib/               # Utilities and Redux store
│   └── types/             # TypeScript definitions
└── docker-compose.yml     # Docker setup
```

---

## 🧪 Testing

### Backend Tests
```bash
cd backend
python -m pytest
```

### Frontend Tests
```bash
cd frontend
npm test
```

---

## 🚀 Deployment

### Environment Variables

**Backend (.env):**
```env
DATABASE_URL=postgresql://user:password@host/database
JWT_SIGNING_KEY=your-secret-key
COOKIE_SECURE=true
CORS_ALLOWED_ORIGINS=https://yourdomain.com
ENVIRONMENT=production
```

**Frontend (.env.local):**
```env
NEXT_PUBLIC_API_BASE_URL=https://api.yourdomain.com
NEXT_PUBLIC_APP_URL=https://yourdomain.com
NEXT_PUBLIC_ENV=production
```

### Docker Deployment
```bash
docker-compose up -d
```

---

## 📚 Documentation

- [JWT Authentication Usage Guide](JWT_AUTH_USAGE.md)
- [Database Setup Guide](backend/DATABASE_SETUP.md)
- [API Documentation](http://localhost:8000/docs) (when running)
