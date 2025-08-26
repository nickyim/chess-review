from datetime import datetime
import json
import asyncio
from fastapi import APIRouter, Depends, status, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, model_validator
from typing import List, Optional
from sqlalchemy.orm import Session, joinedload

from db.models import Game
from core.auth import get_current_user
from core.progress import progress_tracker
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
    player_elo: Optional[int] = Field(1500, description="Player rating for move classification")

    @model_validator(mode="after")
    def exactly_one_field(self):
        filled_fields = [v for v in (self.pgn, self.fen, self.url) if v]
        if len(filled_fields) != 1:
            raise ValueError("Exactly one of pgn, fen, or url must be provided")
        return self

class GameOut(BaseModel):
    id: int
    fen: Optional[str] = None
    pgn: Optional[str] = None
    url: Optional[str] = None
    created_at: Optional[datetime] = None

    class Config:
        from_attributes = True


class GameListOut(BaseModel):
    games: List[GameOut]

    class Config:
        from_attributes = True


class PublicGameOut(BaseModel):
    id: int
    fen: Optional[str] = None
    pgn: Optional[str] = None
    created_at: Optional[datetime] = None
    analysis: Optional[dict] = None

class AnalyzeRequest(BaseModel):
    pgn: Optional[str] = None
    fen: Optional[str] = None
    url: Optional[str] = None
    player_elo: Optional[int] = Field(1500, description="Player rating for move classification (optional)")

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

# ---------- PRIVATE ROUTES ----------
@router.get("", response_model=GameListOut)
async def list_games(
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user)
):
    games = get_user_games(db, current_user.id)
    return {"games": [GameOut.model_validate(g) for g in games]}


@router.get("/{game_id}", response_model=GameOut)
async def get_private_game(
    game_id: int,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user)
):
    """Private route — only game owner can see."""
    game = get_game_by_id(db, game_id)
    if not game or game.user_id != current_user.id:
        raise HTTPException(status_code=404, detail="Game not found")
    return GameOut.model_validate(game)


# ---------- PUBLIC ROUTE ----------
@router.get("/public/{game_id}", response_model=PublicGameOut)
async def get_public_game(game_id: int, db: Session = Depends(get_db)):
    game = (
        db.query(Game)
        .options(joinedload(Game.analyses))
        .filter(Game.id == game_id)
        .first()
    )

    if not game:
        print(f"No game found for ID {game_id}")
        games = db.query(Game).all()
        print(f"All games in DB: {[g.id for g in games]}")
        raise HTTPException(status_code=404, detail="Game not found")

    analysis_data = None
    if game.analyses:
        raw = game.analyses[0].data
        if isinstance(raw, str):
            try:
                analysis_data = json.loads(raw)
            except json.JSONDecodeError:
                analysis_data = None
        elif isinstance(raw, dict):
            analysis_data = raw

    # Optional: enforce public visibility
    # if not game.is_public:
    #     raise HTTPException(status_code=403, detail="This game is private")


    return PublicGameOut(
        id=game.id,
        fen=game.fen,
        pgn=game.pgn,
        created_at=game.created_at,
        analysis=analysis_data
    )

@router.post("/analyze", response_model=AnalyzeResponse)
async def analyze_and_save(
    body: AnalyzeRequest,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user)
):
    # Save game directly without None checks
    game_id = save_game(
        db=db,
        user_id=current_user.id,
        pgn=body.pgn,
        fen=body.fen,
        url=body.url
    )
    game = get_game_by_id(db, game_id)

    # Run analysis
    try:
        analysis_result = run_analysis(
            pgn=game.pgn,
            fen=game.fen,
            player_elo=body.player_elo or 1500
        )
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))
    except RuntimeError as re:
        raise HTTPException(status_code=500, detail=str(re))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Unexpected error: {str(e)}")

    # Save analysis
    save_analysis(db, game_id=game_id, data=analysis_result)

    return {
        "game_id": game.id,
        "pgn": game.pgn,
        "fen": game.fen,
        "url": game.url,
        "analysis": analysis_result
    }


@router.post("/analyze/comprehensive")
async def analyze_pgn_comprehensive(
    body: GameCreate,
    db: Session = Depends(get_db),
    current_user = Depends(get_current_user)
):
    """
    Create a comprehensive analysis of a PGN game with real-time progress tracking.
    Returns immediately with a session_id for progress tracking.
    """
    if not body.pgn:
        raise HTTPException(status_code=400, detail="PGN is required for comprehensive analysis")

    # Save the game first
    game_id = save_game(
        db=db,
        user_id=current_user.id,
        pgn=body.pgn,
        fen=body.fen,
        url=body.url
    )
    
    # Create a progress session
    progress_session_id = progress_tracker.create_session()
    
    # Start analysis in background with simpler thread approach (to avoid semaphore leaks)
    import threading
    from db.database import SessionLocal
    
    def run_background_analysis():
        """Background analysis function with proper resource cleanup"""
        db_session = None
        try:
            # Create a new database session for this thread
            db_session = SessionLocal()
            
            # Run the analysis with progress tracking
            analysis_result = run_analysis(
                pgn=body.pgn,
                comprehensive=True,
                player_elo=body.player_elo or 1500,
                progress_session_id=progress_session_id
            )
            
            # Save comprehensive analysis
            save_analysis(db_session, game_id=game_id, data=analysis_result)
            print(f"Analysis completed successfully for game {game_id}")
            
        except Exception as e:
            print(f"Background analysis error for game {game_id}: {e}")
            # Mark session as failed
            try:
                progress_tracker.update_progress(
                    progress_session_id, 
                    current=0, 
                    total=1, 
                    description=f"Analysis failed: {str(e)}"
                )
            except:
                pass
        finally:
            # Ensure proper cleanup
            if db_session:
                try:
                    db_session.close()
                except:
                    pass
            
            # Clean up progress session with delay to allow frontend to read final state
            import time
            time.sleep(2)  # Give frontend time to read completion status
            try:
                progress_tracker.cleanup_session(progress_session_id)
            except:
                pass
    
    # Use simple daemon thread (avoids ThreadPoolExecutor semaphore issues)
    thread = threading.Thread(target=run_background_analysis, daemon=True)
    thread.start()

    return {
        "game_id": game_id,
        "progress_session_id": progress_session_id,
        "message": "Analysis started. Use progress endpoint to track status."
    }


# New endpoint for streaming progress updates
@router.get("/progress/{session_id}")
async def stream_analysis_progress(session_id: str):
    """
    Stream real-time progress updates for analysis using Server-Sent Events
    """
    async def generate():
        while True:
            progress = progress_tracker.get_progress(session_id)
            if not progress:
                yield f"data: {json.dumps({'error': 'Session not found'})}\n\n"
                break
                
            yield f"data: {json.dumps(progress)}\n\n"
            
            if progress.get("completed", False):
                break
                
            await asyncio.sleep(0.5)  # Update every 500ms
    
    return StreamingResponse(
        generate(),
        media_type="text/plain",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "Content-Type": "text/event-stream"
        }
    )


@router.delete("/{game_id}")
async def delete_game(
    game_id: int,
    db: Session = Depends(get_db),
    current_user = Depends(get_current_user)
):
    """
    Delete a game and its associated analysis.
    Only the owner can delete their game.
    """
    # Get the game and verify ownership
    game = get_game_by_id(db, game_id)
    if not game:
        raise HTTPException(status_code=404, detail="Game not found")
    
    if game.user_id != current_user.id:
        raise HTTPException(status_code=403, detail="You can only delete your own games")
    
    # Delete associated analysis first (due to foreign key constraint)
    from db.models import Analysis
    db.query(Analysis).filter(Analysis.game_id == game_id).delete()
    
    # Delete the game
    db.delete(game)
    db.commit()
    
    return {"message": "Game deleted successfully", "game_id": game_id}


