from sqlalchemy.orm import Session
from .models import User, Game, Analysis, DeviceSession, RefreshTokenFamily, AuthIdentity
from typing import Optional, List
import json
from datetime import datetime, timezone

# ----------------------
# User CRUD
# ----------------------
def get_user_by_id(db: Session, user_id: int):
    """Get user by ID"""
    return db.query(User).filter(User.id == user_id).first()

def get_user_by_email(db: Session, email: str):
    """Get user by email"""
    return db.query(User).filter(User.email == email).first()

def create_user(db: Session, email: str, name: str, roles: List[str] = None, tenant_id: str = None):
    """Create a new user"""
    user = User(
        email=email,
        name=name,
        roles=roles or [],
        tenant_id=tenant_id
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user

class IdentityConflictError(Exception):
    """The email already belongs to a user who signs in with a different method."""


def get_or_create_user_for_identity(
    db: Session, provider: str, subject: str, email: str, name: Optional[str]
) -> User:
    """Find the user linked to (provider, subject), creating user + identity on first login.

    Never links by email: if another user already owns this email, raise instead of
    silently attaching this login to their account.
    """
    identity = db.query(AuthIdentity).filter(
        AuthIdentity.provider == provider, AuthIdentity.subject == subject
    ).first()
    now = datetime.now(timezone.utc)

    if identity:
        identity.email = email
        identity.last_login_at = now
        db.commit()
        return identity.user

    if get_user_by_email(db, email):
        raise IdentityConflictError(email)

    user = User(email=email, name=name or email.split("@")[0], roles=[])
    user.identities.append(AuthIdentity(provider=provider, subject=subject, email=email, last_login_at=now))
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def update_user_last_login(db: Session, user_id: int):
    """Update user's last login timestamp"""
    user = get_user_by_id(db, user_id)
    if user:
        user.last_login_at = datetime.now(timezone.utc)
        db.commit()

def get_user_device_sessions(db: Session, user_id: int):
    """Get all active device sessions for a user"""
    return db.query(DeviceSession).filter(
        DeviceSession.user_id == user_id,
        DeviceSession.is_active == True
    ).order_by(DeviceSession.last_used_at.desc()).all()

# ----------------------
# Device Session CRUD
# ----------------------
def get_device_session_by_id(db: Session, session_id: str):
    """Get device session by session ID"""
    return db.query(DeviceSession).filter(DeviceSession.session_id == session_id).first()

def get_device_session_by_refresh_hash(db: Session, refresh_token_hash: str):
    """Get device session by refresh token hash"""
    return db.query(DeviceSession).filter(
        DeviceSession.refresh_token_hash == refresh_token_hash,
        DeviceSession.is_active == True
    ).first()

def update_device_session_activity(db: Session, session_id: str):
    """Update device session last used timestamp"""
    session = get_device_session_by_id(db, session_id)
    if session:
        session.last_used_at = datetime.now(timezone.utc)
        db.commit()

def cleanup_expired_sessions(db: Session):
    """Clean up expired device sessions"""
    expired_sessions = db.query(DeviceSession).filter(
        DeviceSession.expires_at < datetime.now(timezone.utc),
        DeviceSession.is_active == True
    ).all()
    
    for session in expired_sessions:
        session.is_active = False
    
    db.commit()
    return len(expired_sessions)

# ----------------------
# Refresh Token Family CRUD
# ----------------------
def get_token_family_by_id(db: Session, family_id: str):
    """Get refresh token family by family ID"""
    return db.query(RefreshTokenFamily).filter(RefreshTokenFamily.family_id == family_id).first()

def revoke_token_family(db: Session, family_id: str):
    """Revoke a refresh token family"""
    family = get_token_family_by_id(db, family_id)
    if family:
        family.is_revoked = True
        family.revoked_at = datetime.now(timezone.utc)
        db.commit()
        return True
    return False

# ----------------------
# Game CRUD
# ----------------------
def save_game(
    db: Session,
    user_id: int,
    pgn: Optional[str] = None,
    fen: Optional[str] = None,
    url: Optional[str] = None
) -> int:
    """
    Save a game to the database.
    Only sets non-empty fields (avoids overwriting with None).
    """
    # Build dictionary of provided values, excluding None/empty strings
    fields = {
        "user_id": user_id,
        **{k: v for k, v in {"pgn": pgn, "fen": fen, "url": url}.items() if v}
    }

    # Create and save
    game = Game(**fields)
    db.add(game)
    db.commit()
    db.refresh(game)
    return game.id

def get_user_games(db: Session, user_id: int):
    """Get all games for a specific user"""
    return db.query(Game).filter(Game.user_id == user_id).order_by(Game.created_at.desc()).all()

def get_game_by_id(db: Session, game_id: int):
    """Get a single game by ID"""
    return db.query(Game).filter(Game.id == game_id).first()

# ----------------------
# Analysis CRUD
# ----------------------
def save_analysis(db: Session, game_id: int, data: dict) -> int:
    """Save analysis for a given game"""
    analysis = Analysis(game_id=game_id, data=data)
    db.add(analysis)
    db.commit()
    db.refresh(analysis)
    return analysis.id

def get_analysis_by_game_id(db: Session, game_id: int):
    """Get analysis for a given game"""
    return db.query(Analysis).filter(Analysis.game_id == game_id).first()
