#!/usr/bin/env python3
"""
Database initialization script
Creates all tables defined in models.py
"""

from db.database import engine
from db.models import Base

def init_db():
    """Initialize the database by creating all tables"""
    print("🔧 Initializing database...")
    
    try:
        # Create all tables
        Base.metadata.create_all(bind=engine)
        print("✅ Database tables created successfully!")
        
        # List created tables
        inspector = engine.dialect.inspector(engine)
        tables = inspector.get_table_names()
        print(f"📋 Created tables: {', '.join(tables)}")
        
    except Exception as e:
        print(f"❌ Error creating database tables: {e}")
        raise

if __name__ == "__main__":
    init_db() 