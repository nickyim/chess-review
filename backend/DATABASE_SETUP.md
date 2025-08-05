# Database Setup Guide for Supabase

## Overview
This guide explains how to set up your FastAPI backend to work with Supabase PostgreSQL database.

## Prerequisites
- Supabase project created
- Database connection string from Supabase
- Python environment with required dependencies

## 1. Environment Configuration

### Create .env file
```bash
# Copy the example file
cp env.example .env

# Edit .env with your Supabase credentials
DATABASE_URL=postgresql://postgres:[YOUR-PASSWORD]@db.[YOUR-PROJECT-REF].supabase.co:5432/postgres
SECRET_KEY=your-secure-jwt-secret-key
```

### Get Supabase Connection String
1. Go to your Supabase project dashboard
2. Navigate to Settings → Database
3. Copy the connection string
4. Replace `[YOUR-PASSWORD]` with your database password

## 2. Database Tables

Your models are already defined in `db/models.py`:

### Users Table
```sql
CREATE TABLE users (
    id SERIAL PRIMARY KEY,
    email VARCHAR UNIQUE NOT NULL,
    name VARCHAR,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
);
```

### Games Table
```sql
CREATE TABLE games (
    id SERIAL PRIMARY KEY,
    user_id INTEGER REFERENCES users(id),
    pgn TEXT,
    fen TEXT,
    game_url TEXT,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
);
```

## 3. Database Management

### Test Connection
```bash
python manage_db.py test
```

### List Tables
```bash
python manage_db.py tables
```

### List Users
```bash
python manage_db.py users
```

### List Games
```bash
python manage_db.py games
```

## 4. Database Migrations with Alembic

### Initialize Alembic (Already done)
```bash
alembic init alembic
```

### Create Migration
```bash
# Create a new migration
alembic revision --autogenerate -m "Description of changes"

# Apply migrations
alembic upgrade head

# Check current migration status
alembic current

# Check migration history
alembic history
```

### Manual Database Setup (Alternative)
If you prefer to create tables manually:

```bash
# Initialize database tables
python init_db.py
```

## 5. API Endpoints

### Authentication
- `POST /api/auth/create-user` - Create user and get JWT token
- `GET /api/auth/me` - Get current user info

### Game Management
- `POST /api/upload` - Upload a chess game

## 6. Troubleshooting

### Connection Issues
1. **DNS Resolution Error**: Check your Supabase URL
2. **Authentication Error**: Verify username/password
3. **Network Error**: Check firewall/network settings

### Common Solutions
```bash
# Test DNS resolution
nslookup db.your-project-ref.supabase.co

# Test connection with psql
psql "postgresql://postgres:password@db.project-ref.supabase.co:5432/postgres"

# Check environment variables
python -c "from core.config import settings; print(settings.DATABASE_URL)"
```

### Database Connection Parameters
The connection includes these optimizations:
- `pool_pre_ping=True` - Verify connections before use
- `pool_recycle=300` - Recycle connections every 5 minutes
- `echo=False` - Disable SQL logging (set to True for debugging)

## 7. Production Deployment

### Environment Variables
Set these in your production environment:
```bash
DATABASE_URL=your-production-supabase-url
SECRET_KEY=your-production-jwt-secret
```

### Security Best Practices
- ✅ Use environment variables for sensitive data
- ✅ Never commit .env files to version control
- ✅ Use different keys for development/production
- ✅ Enable SSL for database connections
- ✅ Use connection pooling for better performance

## 8. Development Workflow

### Daily Development
1. Start your FastAPI server: `uvicorn main:app --reload`
2. Test API endpoints
3. Create migrations when model changes: `alembic revision --autogenerate -m "Change description"`
4. Apply migrations: `alembic upgrade head`

### Database Changes
1. Update models in `db/models.py`
2. Generate migration: `alembic revision --autogenerate -m "Add new field"`
3. Review migration file in `alembic/versions/`
4. Apply migration: `alembic upgrade head`
5. Test the changes

## 9. File Structure
```
backend/
├── db/
│   ├── __init__.py
│   ├── database.py      # Database connection
│   ├── models.py        # SQLAlchemy models
│   └── utils.py         # Database utilities
├── alembic/             # Migration files
│   ├── env.py           # Alembic configuration
│   └── versions/        # Migration scripts
├── manage_db.py         # Database management tool
├── init_db.py           # Database initialization
└── .env                 # Environment variables
```

## 10. Next Steps
Once your database connection is working:
1. Test the API endpoints
2. Create some test users and games
3. Verify JWT authentication works
4. Set up your frontend to use the API 