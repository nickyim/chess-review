#!/usr/bin/env python3
"""
Database management script
Handles common database operations
"""

import argparse
from db.database import engine, SessionLocal
from db.models import User, Game
from sqlalchemy import text

def test_connection():
    """Test database connection"""
    print("🔍 Testing database connection...")
    
    try:
        with engine.connect() as connection:
            result = connection.execute(text("SELECT version();"))
            version = result.fetchone()[0]
            print(f"✅ Connected to PostgreSQL: {version}")
            return True
    except Exception as e:
        print(f"❌ Database connection failed: {e}")
        return False

def list_tables():
    """List all tables in the database"""
    print("📋 Listing database tables...")
    
    try:
        inspector = engine.dialect.inspector(engine)
        tables = inspector.get_table_names()
        
        if tables:
            print("✅ Found tables:")
            for table in tables:
                print(f"  - {table}")
        else:
            print("ℹ️  No tables found in database")
            
    except Exception as e:
        print(f"❌ Error listing tables: {e}")

def list_users():
    """List all users in the database"""
    print("👥 Listing users...")
    
    db = SessionLocal()
    try:
        users = db.query(User).all()
        
        if users:
            print(f"✅ Found {len(users)} users:")
            for user in users:
                print(f"  - ID: {user.id}, Email: {user.email}, Name: {user.name}")
        else:
            print("ℹ️  No users found")
            
    except Exception as e:
        print(f"❌ Error listing users: {e}")
    finally:
        db.close()

def list_games():
    """List all games in the database"""
    print("🎮 Listing games...")
    
    db = SessionLocal()
    try:
        games = db.query(Game).all()
        
        if games:
            print(f"✅ Found {len(games)} games:")
            for game in games:
                print(f"  - ID: {game.id}, User ID: {game.user_id}, URL: {game.game_url}")
        else:
            print("ℹ️  No games found")
            
    except Exception as e:
        print(f"❌ Error listing games: {e}")
    finally:
        db.close()

def main():
    parser = argparse.ArgumentParser(description="Database management tool")
    parser.add_argument("action", choices=["test", "tables", "users", "games"], 
                       help="Action to perform")
    
    args = parser.parse_args()
    
    if args.action == "test":
        test_connection()
    elif args.action == "tables":
        list_tables()
    elif args.action == "users":
        list_users()
    elif args.action == "games":
        list_games()

if __name__ == "__main__":
    main() 