from sqlalchemy.orm import Session
from .models import User, Game, Analysis
from typing import Optional
import json

# ----------------------
# User CRUD
# ----------------------
def get_user_by_id(db: Session, user_id: int):
    """Get user by ID"""
    return db.query(User).filter(User.id == user_id).first()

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
