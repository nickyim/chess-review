from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from db import save_game, get_user_games
from core.auth import get_current_user
from analysis.run import run_analysis

router = APIRouter(prefix="/api", tags=["Game"])

class GameUploadRequest(BaseModel):
    pgn: str = Field(..., description="PGN of the chess game")
    fen: str = Field(..., description="FEN of the final position")
    url: str = Field(..., description="Source URL (e.g. chess.com)")

@router.get("/games")
async def get_games(current_user = Depends(get_current_user)):
    """Get all games for the current user"""
    games = get_user_games(current_user.id)
    return {"games": games}

@router.post("/analyze")
async def analyze_game(game_data: GameUploadRequest, current_user=Depends(get_current_user)):
    """
    Analyze and store the user's game.
    """
    # Save game to DB
    save_game(
        user_id=current_user.id,
        pgn=game_data.pgn,
        fen=game_data.fen,
        url=game_data.url
    )

    # Analyze using your engine/model
    result = run_analysis(
        pgn=game_data.pgn,
        fen=game_data.fen
    )

    return {"message": "Game analyzed successfully", "data": result}
