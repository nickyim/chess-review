# backend/api/routes/games.py
from datetime import datetime
from fastapi import APIRouter, Depends, status, HTTPException
from pydantic import BaseModel, Field, model_validator
from typing import List, Optional
from sqlalchemy.orm import Session

from core.auth import get_current_user
from db.database import get_db
from db.crud import (
    get_user_games,
    save_game,
    get_game_by_id,
    save_analysis
)
from analysis.run import run_analysis

router = APIRouter()

# ----------------------
# Schemas
# ----------------------
class GameCreate(BaseModel):
    pgn: Optional[str] = Field(None, description="PGN of the chess game")
    fen: Optional[str] = Field(None, description="FEN of a key/final position")
    url: Optional[str] = Field(None, description="Source URL (e.g., chess.com)")

    @model_validator(mode="after")
    def exactly_one_field(self):
        filled_fields = [v for v in (self.pgn, self.fen, self.url) if v]
        if len(filled_fields) != 1:
            raise ValueError("Exactly one of pgn, fen, or url must be provided")
        return self

class GameOut(BaseModel):
    id: int
    pgn: Optional[str] = None
    fen: Optional[str] = None
    url: Optional[str] = None
    created_at: Optional[datetime] = None

    class Config:
        from_attributes = True

class GameListOut(BaseModel):
    games: List[GameOut]

    class Config:
        from_attributes = True

class AnalyzeRequest(BaseModel):
    pgn: Optional[str] = None
    fen: Optional[str] = None
    url: Optional[str] = None

    @model_validator(mode="after")
    def exactly_one_field(self):
        filled = [v for v in (self.pgn, self.fen, self.url) if v]
        if len(filled) != 1:
            raise ValueError("Exactly one of pgn, fen, or url must be provided.")
        return self

class AnalyzeResponse(BaseModel):
    game_id: int
    pgn: Optional[str]
    fen: Optional[str]
    url: Optional[str]
    analysis: dict

# ----------------------
# Routes
# ----------------------
@router.get("", response_model=GameListOut)
async def list_games(
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user)
):
    games = get_user_games(db, current_user.id)
    return {"games": [GameOut.model_validate(g) for g in games]}

@router.post("", status_code=status.HTTP_201_CREATED, response_model=GameOut)
async def create_game(
    body: GameCreate,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user)
):
    game_id = save_game(
        db=db,
        user_id=current_user.id,
        pgn=body.pgn,
        fen=body.fen,
        url=body.url
    )
    return GameOut.model_validate(get_game_by_id(db, game_id))

@router.get("/{game_id}", response_model=GameOut)
async def get_game(
    game_id: int,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user)
):
    game = get_game_by_id(db, game_id)
    if not game or game.user_id != current_user.id:
        raise HTTPException(status_code=404, detail="Game not found")
    return GameOut.model_validate(game)

@router.post("/analyze", response_model=AnalyzeResponse)
async def analyze_and_save(
    body: AnalyzeRequest,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user)
):
    # 1. Save game
    game_id = save_game(
        db=db,
        user_id=current_user.id,
        pgn=body.pgn,
        fen=body.fen,
        url=body.url
    )
    game = get_game_by_id(db, game_id)

    # 2. Run analysis
    analysis_result = run_analysis(pgn=game.pgn, fen=game.fen)

    # 3. Save analysis in DB
    save_analysis(db, game_id=game_id, data=analysis_result)

    return {
        "game_id": game.id,
        "pgn": game.pgn,
        "fen": game.fen,
        "url": game.url,
        "analysis": analysis_result
    }
