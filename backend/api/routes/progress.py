"""
Progress tracking endpoints for game analysis
"""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from db.deps import get_db
from db.models import Game
from core.auth import get_current_user

router = APIRouter()


@router.get("/games/{game_id}/progress")
async def get_analysis_progress(
    game_id: int,
    db: Session = Depends(get_db),
    current_user = Depends(get_current_user)
):
    """
    Get analysis progress for a game
    Returns progress information including analyzed moves vs total moves
    """
    # Get the game
    game = db.query(Game).filter(Game.id == game_id, Game.user_id == current_user.id).first()
    
    if not game:
        raise HTTPException(status_code=404, detail="Game not found")
    
    # If we have analyses, count them
    total_analyses = len(game.analyses) if game.analyses else 0
    
    # Estimate total moves from PGN if available
    total_moves = 1  # Default
    if game.pgn:
        # Count move numbers in PGN (rough estimate)
        import re
        move_matches = re.findall(r'\d+\.', game.pgn)
        total_moves = len(move_matches) * 2 if move_matches else 1
    
    # Analysis is complete if we have comprehensive analysis data
    completed = total_analyses > 0 and (total_analyses >= total_moves or not game.pgn)
    
    return {
        "game_id": game_id,
        "completed": completed,
        "analyzed_moves": total_analyses,
        "total_moves": total_moves,
        "progress_percentage": min(100, (total_analyses / total_moves) * 100) if total_moves > 0 else 100
    }
