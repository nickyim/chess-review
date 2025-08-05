from sqlalchemy.orm import Session
from .models import User, Game
from .database import SessionLocal

def get_user_by_id(user_id: int):
    """Get user by ID using a new database session"""
    db = SessionLocal()
    try:
        return db.query(User).filter(User.id == user_id).first()
    finally:
        db.close()

def save_game(user_id, pgn, fen, url):
    """Save a new game using a new database session"""
    db = SessionLocal()
    try:
        game = Game(user_id=user_id, pgn=pgn, fen=fen, game_url=url)
        db.add(game)
        db.commit()
        db.refresh(game)
        return game
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()

def get_user_games(user_id: int):
    """Get all games for a specific user"""
    db = SessionLocal()
    try:
        games = db.query(Game).filter(Game.user_id == user_id).order_by(Game.created_at.desc()).all()
        return [
            {
                "id": game.id,
                "user_id": game.user_id,
                "pgn": game.pgn,
                "fen": game.fen,
                "game_url": game.game_url,
                "created_at": game.created_at.isoformat() if game.created_at else None
            }
            for game in games
        ]
    finally:
        db.close()
