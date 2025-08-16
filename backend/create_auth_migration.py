#!/usr/bin/env python3
"""
Script to create database migration for auth tables.
Run this after setting up your database connection.
"""

import os
import sys
from pathlib import Path

# Add the backend directory to the Python path
backend_dir = Path(__file__).parent
sys.path.insert(0, str(backend_dir))

from alembic import command
from alembic.config import Config

def create_auth_migration():
    """Create a new migration for auth tables"""
    
    # Get the alembic config
    alembic_cfg = Config("alembic.ini")
    
    try:
        # Create a new migration
        command.revision(
            alembic_cfg,
            message="Add auth tables (users, device_sessions, refresh_token_families)",
            autogenerate=True
        )
        print("✅ Migration created successfully!")
        print("\nNext steps:")
        print("1. Review the generated migration file in alembic/versions/")
        print("2. Run: alembic upgrade head")
        print("3. Start your FastAPI server")
        
    except Exception as e:
        print(f"❌ Error creating migration: {e}")
        print("\nTroubleshooting:")
        print("1. Make sure your database is running")
        print("2. Check your DATABASE_URL in .env")
        print("3. Ensure all models are imported in your alembic env.py")

if __name__ == "__main__":
    create_auth_migration()
