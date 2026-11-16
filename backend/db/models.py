# backend/db/models.py

from sqlalchemy import Column, Integer, String, Text, ForeignKey, DateTime, Index, Boolean, JSON, UniqueConstraint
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
    identities = relationship("AuthIdentity", back_populates="user", cascade="all, delete-orphan")


class AuthIdentity(Base):
    """A login method linked to a user, e.g. ("google", "<google sub>").

    One user can have many identities (Google now, GitHub/password later).
    Lookups go by (provider, subject), which providers guarantee is stable,
    unlike email addresses.
    """
    __tablename__ = 'auth_identities'

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey('users.id', ondelete='CASCADE'), nullable=False)
    provider = Column(String(32), nullable=False)
    subject = Column(String(255), nullable=False)
    email = Column(String, nullable=True)  # email as reported by the provider at last login
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    last_login_at = Column(DateTime(timezone=True), nullable=True)

    user = relationship("User", back_populates="identities")

    __table_args__ = (
        UniqueConstraint('provider', 'subject', name='uq_auth_identities_provider_subject'),
        Index('idx_auth_identities_user_id', 'user_id'),
    )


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
    """One analysis of a game.

    `data` is what the frontend renders: positions + engine results + labels.
    For analyses produced by the job queue, `engine_data` additionally holds the
    raw per-ply engine output (no labels), so labels can be recomputed with
    newer classifier rules without running Stockfish again. `classifier_version`
    records which rules produced the labels in `data`.
    Rows saved before the job queue have engine_data = NULL ("outdated format").
    """
    __tablename__ = 'analyses'

    id = Column(Integer, primary_key=True)
    game_id = Column(Integer, ForeignKey('games.id'), nullable=False)
    data = Column(JSONB, nullable=False)             # Rendered analysis: positions, evals, labels
    engine_data = Column(JSONB, nullable=True)       # Raw engine output per ply (no labels)
    classifier_version = Column(Integer, nullable=True)
    rating_override = Column(Integer, nullable=True)  # player_elo the user typed, if any
    # The job that produced this row; unique so re-running a job overwrites instead of duplicating.
    job_id = Column(Integer, ForeignKey('analysis_jobs.id', ondelete='SET NULL', name='fk_analyses_job_id'), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    # Relationships
    game = relationship("Game", back_populates="analyses")

    __table_args__ = (UniqueConstraint('job_id', name='uq_analyses_job_id'),)


class AnalysisJob(Base):
    """A queued/running/finished full-game analysis. Workers claim rows with
    SELECT ... FOR UPDATE SKIP LOCKED (see jobs/queue.py)."""
    __tablename__ = 'analysis_jobs'

    id = Column(Integer, primary_key=True)
    public_id = Column(String(36), unique=True, nullable=False)  # unguessable id for the progress stream
    game_id = Column(Integer, ForeignKey('games.id', ondelete='CASCADE'), nullable=False)
    user_id = Column(Integer, ForeignKey('users.id', ondelete='CASCADE'), nullable=False)
    priority = Column(Integer, nullable=False, default=0, server_default='0')        # 0 = user waiting, 1 = background
    status = Column(String(16), nullable=False, default='queued', server_default='queued')  # queued|running|done|failed
    rating_override = Column(Integer, nullable=True)
    progress_done = Column(Integer, nullable=False, default=0, server_default='0')
    progress_total = Column(Integer, nullable=False, default=0, server_default='0')
    attempts = Column(Integer, nullable=False, default=0, server_default='0')
    max_attempts = Column(Integer, nullable=False, default=3, server_default='3')
    lease_expires_at = Column(DateTime(timezone=True), nullable=True)
    worker_id = Column(String(128), nullable=True)
    error = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    started_at = Column(DateTime(timezone=True), nullable=True)
    finished_at = Column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        Index('idx_analysis_jobs_claim', 'status', 'priority', 'created_at'),
        Index('idx_analysis_jobs_user_status', 'user_id', 'status'),
        Index('idx_analysis_jobs_game', 'game_id'),
    )


class RateLimitEvent(Base):
    """One request counted by a rate limiter (sliding window, shared across API processes)."""
    __tablename__ = 'rate_limit_events'

    id = Column(Integer, primary_key=True)
    bucket = Column(String(64), nullable=False)
    key = Column(String(128), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        Index('idx_rate_limit_events_lookup', 'bucket', 'key', 'created_at'),
    )


# Index for faster lookups on Analysis by game_id
Index('idx_analysis_game_id', Analysis.game_id)
