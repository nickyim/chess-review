# backend/api/routes.py
from fastapi import APIRouter, Request, HTTPException, Depends
from pydantic import BaseModel
from db import save_game, get_user_games
from core.auth import get_current_user

router = APIRouter()

class GameUploadRequest(BaseModel):
    pgn: str
    fen: str
    url: str

@router.post("/api/upload")
async def upload_game(
    game_data: GameUploadRequest,
    current_user = Depends(get_current_user)
):
    """Upload a chess game with JWT authentication"""
    save_game(
        user_id=current_user.id,
        pgn=game_data.pgn,
        fen=game_data.fen,
        url=game_data.url
    )

    return {"status": "ok", "message": "Game uploaded successfully"}

@router.get("/api/games")
async def get_games(current_user = Depends(get_current_user)):
    """Get all games for the current user"""
    games = get_user_games(current_user.id)
    return {"games": games}
