#!/usr/bin/env python3
"""
Quick start script for the Chess Review JWT Auth System.
This script helps you set up the auth system quickly.
"""

import os
import sys
import subprocess
import secrets
from pathlib import Path

def run_command(command, cwd=None, check=True):
    """Run a shell command"""
    try:
        result = subprocess.run(
            command,
            shell=True,
            cwd=cwd,
            check=check,
            capture_output=True,
            text=True
        )
        return result.stdout.strip()
    except subprocess.CalledProcessError as e:
        print(f"❌ Command failed: {command}")
        print(f"Error: {e.stderr}")
        return None

def generate_secret_key():
    """Generate a secure secret key"""
    return secrets.token_urlsafe(32)

def setup_backend():
    """Set up the backend"""
    print("🔧 Setting up backend...")
    
    backend_dir = Path("backend")
    
    # Check if backend directory exists
    if not backend_dir.exists():
        print("❌ Backend directory not found!")
        return False
    
    # Install Python dependencies
    print("📦 Installing Python dependencies...")
    if not run_command("pip install -r requirements.txt", cwd=backend_dir):
        return False
    
    # Create .env file if it doesn't exist
    env_file = backend_dir / ".env"
    env_backend_file = backend_dir / "env.backend"
    
    if not env_file.exists() and env_backend_file.exists():
        print("📝 Renaming env.backend to .env...")
        env_backend_file.rename(env_file)
        print("✅ .env file created!")
    elif not env_file.exists():
        print("📝 Creating .env file...")
        secret_key = generate_secret_key()
        csrf_secret = generate_secret_key()
        
        env_content = f"""# Database
DATABASE_URL=postgresql://user:password@localhost/chess_review

# JWT Settings
JWT_ISSUER=chess-review-api
JWT_AUDIENCE=chess-review-client
JWT_ACCESS_TTL_MINUTES=12
JWT_REFRESH_TTL_DAYS=21
JWT_ABSOLUTE_TTL_HOURS=10

# JWT Keys (HS256 for development)
JWT_SIGNING_KEY={secret_key}

# Cookie Settings
COOKIE_DOMAIN=
COOKIE_SECURE=false
COOKIE_SAMESITE=Lax
COOKIE_HTTPONLY=true

# CORS Settings
CORS_ALLOWED_ORIGINS=http://localhost:3000,http://127.0.0.1:3000

# Security
CSRF_SECRET={csrf_secret}
RATE_LIMIT_LOGIN_PER_MIN=5
RATE_LIMIT_REFRESH_PER_MIN=10

# Idle timeout settings
IDLE_TIMEOUT_MINUTES=15
IDLE_WARNING_SECONDS=90

# Environment
ENVIRONMENT=development
LOG_LEVEL=INFO
"""
        
        with open(env_file, 'w') as f:
            f.write(env_content)
        
        print("✅ .env file created!")
    
    # Create database migration
    print("🗄️ Creating database migration...")
    if not run_command("python create_auth_migration.py", cwd=backend_dir):
        print("⚠️ Migration creation failed. You may need to set up your database first.")
        print("   Please run: python create_auth_migration.py manually after setting up your database.")
    
    return True

def setup_frontend():
    """Set up the frontend"""
    print("🔧 Setting up frontend...")
    
    frontend_dir = Path("frontend")
    
    # Check if frontend directory exists
    if not frontend_dir.exists():
        print("❌ Frontend directory not found!")
        return False
    
    # Install Node.js dependencies
    print("📦 Installing Node.js dependencies...")
    if not run_command("npm install", cwd=frontend_dir):
        return False
    
    # Create .env.local file if it doesn't exist
    env_local_file = frontend_dir / ".env.local"
    env_frontend_file = frontend_dir / "env.frontend"
    
    if not env_local_file.exists() and env_frontend_file.exists():
        print("📝 Renaming env.frontend to .env.local...")
        env_frontend_file.rename(env_local_file)
        print("✅ .env.local file created!")
    elif not env_local_file.exists():
        print("📝 Creating .env.local file...")
        
        env_content = """# API Configuration
NEXT_PUBLIC_API_BASE_URL=http://localhost:8000
NEXT_PUBLIC_APP_URL=http://localhost:3000

# Auth Settings
NEXT_PUBLIC_IDLE_TIMEOUT_MINUTES=15
NEXT_PUBLIC_IDLE_WARNING_SECONDS=90
NEXT_PUBLIC_REFRESH_PROACTIVE_SECONDS=60

# Environment
NEXT_PUBLIC_ENV=development

# Bot protection (if used)
NEXT_PUBLIC_BOT_PROTECTION_SITEKEY=
"""
        
        with open(env_local_file, 'w') as f:
            f.write(env_content)
        
        print("✅ .env.local file created!")
    
    return True

def main():
    """Main setup function"""
    print("🚀 Chess Review JWT Auth System - Quick Start")
    print("=" * 50)
    
    # Check if we're in the right directory
    if not Path("backend").exists() or not Path("frontend").exists():
        print("❌ Please run this script from the project root directory!")
        print("   Make sure you have both 'backend' and 'frontend' directories.")
        return
    
    # Setup backend
    if not setup_backend():
        print("❌ Backend setup failed!")
        return
    
    # Setup frontend
    if not setup_frontend():
        print("❌ Frontend setup failed!")
        return
    
    print("\n✅ Setup completed successfully!")
    print("\n📋 Next steps:")
    print("1. Set up your database (PostgreSQL recommended)")
    print("2. Update the DATABASE_URL in backend/.env")
    print("3. Run database migration: cd backend && alembic upgrade head")
    print("4. Start the backend: cd backend && python -m uvicorn main:app --reload")
    print("5. Start the frontend: cd frontend && npm run dev")
    print("6. Open http://localhost:3000 in your browser")
    print("\n📚 For detailed documentation, see JWT_AUTH_USAGE.md")
    print("\n🔒 Security notes:")
    print("- Change default secrets in production")
    print("- Use RS256 JWT algorithm in production")
    print("- Enable HTTPS and secure cookies in production")
    print("\n📁 Environment files:")
    print("- Backend: backend/.env (created from env.backend)")
    print("- Frontend: frontend/.env.local (created from env.frontend)")

if __name__ == "__main__":
    main()
