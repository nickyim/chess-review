# backend/db/models.py

from sqlalchemy import Column, Integer, String, Text, ForeignKey, DateTime, Index, Boolean, JSON
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.sql import func
from sqlalchemy.orm import relationship
from .database import Base


class User(Base):
    __tablename__ = 'users'

    id = Column(Integer, primary_key=True)
    email = Column(String, unique=True, nullable=False)
    name = Column(String)
    password_hash = Column(String, nullable=True)  # For future password auth
    is_active = Column(Boolean, default=True)
    roles = Column(JSON, default=list)  # List of role strings
    tenant_id = Column(String, nullable=True)  # For multi-tenancy
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    last_login_at = Column(DateTime(timezone=True), nullable=True)

    # Relationships
    games = relationship("Game", back_populates="user", cascade="all, delete-orphan")
    device_sessions = relationship("DeviceSession", back_populates="user", cascade="all, delete-orphan")


class DeviceSession(Base):
    __tablename__ = 'device_sessions'

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey('users.id'), nullable=False)
    session_id = Column(String, unique=True, nullable=False)  # UUID for the session
    refresh_token_hash = Column(String, nullable=False)  # Hashed refresh token
    user_agent = Column(String, nullable=True)
    ip_address = Column(String, nullable=True)
    location_data = Column(JSONB, nullable=True)  # Approximate location
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    last_used_at = Column(DateTime(timezone=True), server_default=func.now())
    expires_at = Column(DateTime(timezone=True), nullable=False)

    # Relationships
    user = relationship("User", back_populates="device_sessions")

    # Indexes
    __table_args__ = (
        Index('idx_device_sessions_user_id', 'user_id'),
        Index('idx_device_sessions_session_id', 'session_id'),
        Index('idx_device_sessions_refresh_hash', 'refresh_token_hash'),
    )


class RefreshTokenFamily(Base):
    __tablename__ = 'refresh_token_families'

    id = Column(Integer, primary_key=True)
    session_id = Column(String, ForeignKey('device_sessions.session_id'), nullable=False)
    family_id = Column(String, unique=True, nullable=False)  # UUID for the token family
    is_revoked = Column(Boolean, default=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    revoked_at = Column(DateTime(timezone=True), nullable=True)


class Game(Base):
    __tablename__ = 'games'

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey('users.id'), nullable=False)
    pgn = Column(Text, nullable=True)                # Full PGN notation (can be large)
    fen = Column(String(100), nullable=True)         # Single board position (short)
    url = Column(String(2048), nullable=True)        # Game link
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    # Relationships
    user = relationship("User", back_populates="games")
    analyses = relationship("Analysis", back_populates="game", cascade="all, delete-orphan")


class Analysis(Base):
    __tablename__ = 'analyses'

    id = Column(Integer, primary_key=True)
    game_id = Column(Integer, ForeignKey('games.id'), nullable=False)
    data = Column(JSONB, nullable=False)             # Engine analysis, move-by-move or position-based
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    # Relationships
    game = relationship("Game", back_populates="analyses")


# Index for faster lookups on Analysis by game_id
Index('idx_analysis_game_id', Analysis.game_id)
