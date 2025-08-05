#!/usr/bin/env python3
"""
Quick Start Script for Chess Review Backend
Helps you get started with the database and API
"""

import os
import sys

def check_environment():
    """Check if environment is properly configured"""
    print("🔍 Checking environment...")
    
    # Check if .env file exists
    if not os.path.exists('.env'):
        print("❌ .env file not found!")
        print("📝 Please create a .env file with your Supabase credentials:")
        print("   DATABASE_URL=postgresql://postgres:password@db.project-ref.supabase.co:5432/postgres")
        print("   SECRET_KEY=your-secure-jwt-secret-key")
        return False
    
    # Check if DATABASE_URL is set
    try:
        from core.config import settings
        if "supabase.co" not in settings.DATABASE_URL:
            print("⚠️  DATABASE_URL doesn't appear to be a Supabase URL")
            print(f"   Current: {settings.DATABASE_URL[:50]}...")
        else:
            print("✅ DATABASE_URL configured")
        
        if settings.SECRET_KEY == "dev-secret-key-change-in-production":
            print("⚠️  Using default SECRET_KEY - change this in production")
        else:
            print("✅ SECRET_KEY configured")
            
        return True
        
    except Exception as e:
        print(f"❌ Error loading configuration: {e}")
        return False

def test_imports():
    """Test if all modules can be imported"""
    print("\n🔍 Testing imports...")
    
    try:
        from db.database import engine, SessionLocal
        print("✅ Database modules imported")
        
        from db.models import User, Game
        print("✅ Models imported")
        
        from core.auth import create_access_token, verify_token
        print("✅ Auth modules imported")
        
        from api.routes import router
        print("✅ API routes imported")
        
        from main import app
        print("✅ Main application imported")
        
        return True
        
    except Exception as e:
        print(f"❌ Import error: {e}")
        return False

def show_next_steps():
    """Show next steps for the user"""
    print("\n🚀 Next Steps:")
    print("1. Fix your Supabase connection URL if needed")
    print("2. Test database connection: python manage_db.py test")
    print("3. Initialize database: python init_db.py")
    print("4. Start the server: uvicorn main:app --reload")
    print("5. Test the API at: http://localhost:8000/docs")
    
    print("\n📚 Useful Commands:")
    print("   python manage_db.py test      # Test database connection")
    print("   python manage_db.py tables    # List database tables")
    print("   python manage_db.py users     # List users")
    print("   python manage_db.py games     # List games")
    print("   alembic upgrade head          # Apply database migrations")
    print("   uvicorn main:app --reload     # Start development server")

def main():
    print("🎯 Chess Review Backend - Quick Start")
    print("=" * 40)
    
    # Check environment
    env_ok = check_environment()
    
    # Test imports
    imports_ok = test_imports()
    
    if env_ok and imports_ok:
        print("\n✅ All checks passed! Your backend is ready to go.")
    else:
        print("\n❌ Some issues found. Please fix them before proceeding.")
    
    show_next_steps()

if __name__ == "__main__":
    main() 