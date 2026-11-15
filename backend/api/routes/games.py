from datetime import datetime
import json
import asyncio
import logging
import chess
from fastapi import APIRouter, Depends, status, HTTPException
from fastapi.responses import StreamingResponse
from starlette.concurrency import run_in_threadpool
from pydantic import BaseModel, Field, model_validator
from typing import List, Optional, Dict, Any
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
from core.config import settings
from core.rate_limit import per_user_limit
from engine.stockfish_runner import EngineUnavailableError

logger = logging.getLogger(__name__)

router = APIRouter()

# A long real game is ~10-20KB of PGN; this just stops abuse.
MAX_PGN_CHARS = 50_000
MAX_FEN_CHARS = 100

move_analysis_limit = per_user_limit(settings.RATE_LIMIT_MOVE_ANALYSIS_PER_MIN)
game_analysis_limit = per_user_limit(settings.RATE_LIMIT_GAME_ANALYSIS_PER_MIN)

# ----------------------
# Schemas
# ----------------------
class GameCreate(BaseModel):
    pgn: Optional[str] = Field(None, max_length=MAX_PGN_CHARS, description="PGN of the chess game")
    fen: Optional[str] = Field(None, max_length=MAX_FEN_CHARS, description="FEN of a key/final position")
    url: Optional[str] = Field(None, description="Source URL (e.g., chess.com)")
    player_elo: Optional[int] = Field(1500, ge=100, le=3500, description="Player rating for move classification")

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
    pgn: Optional[str] = Field(None, max_length=MAX_PGN_CHARS)
    fen: Optional[str] = Field(None, max_length=MAX_FEN_CHARS)
    url: Optional[str] = None
    player_elo: Optional[int] = Field(1500, ge=100, le=3500, description="Player rating for move classification (optional)")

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
    current_user=Depends(game_analysis_limit)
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

    # Run analysis in a worker thread: Stockfish calls block
    try:
        analysis_result = await run_in_threadpool(
            run_analysis,
            pgn=game.pgn,
            fen=game.fen,
            player_elo=body.player_elo or 1500
        )
    except EngineUnavailableError:
        raise HTTPException(status_code=503, detail="Analysis engines are busy, try again shortly")
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))
    except Exception:
        logger.exception("Analysis failed for game %s", game_id)
        raise HTTPException(status_code=500, detail="Analysis failed")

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
    current_user = Depends(game_analysis_limit)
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
            logger.info("Analysis completed successfully for game %s", game_id)

        except Exception as e:
            logger.exception("Background analysis error for game %s", game_id)
            # Mark session as failed
            busy = isinstance(e, EngineUnavailableError)
            try:
                progress_tracker.update_progress(
                    progress_session_id,
                    current=0,
                    total=1,
                    description="Analysis failed: engines are busy, try again shortly" if busy else "Analysis failed"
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


class SingleMoveAnalysisRequest(BaseModel):
    fen: str = Field(..., max_length=MAX_FEN_CHARS, description="FEN position before the move")
    move: str = Field(..., min_length=4, max_length=5, description="Move in UCI format (e.g., 'e2e4')")
    player_elo: Optional[int] = Field(1500, ge=100, le=3500, description="Player rating for move classification")

class SingleMoveAnalysisResponse(BaseModel):
    move: str
    fen_before: str
    fen_after: str
    analysis: Dict[str, Any]
    classification: Optional[Dict[str, Any]] = None


def _analyze_single_move(board_before: chess.Board, move: chess.Move, player_elo: int) -> Dict[str, Any]:
    """Blocking engine work for /analyze/move; runs in a worker thread."""
    from engine.stockfish_runner import run_stockfish_analysis
    from analysis.classifier import classify_move

    board_after = board_before.copy()
    board_after.push(move)

    analysis_before = run_stockfish_analysis(board_before.fen())
    best_move_uci = analysis_before.get("best_move")

    analysis_after = run_stockfish_analysis(board_after.fen())
    analysis_best = analysis_after

    # If the engine's top choice wasn't played, evaluate it for comparison.
    # (If it was, the "after" position already is the best position.)
    if best_move_uci and best_move_uci != move.uci():
        best_move = chess.Move.from_uci(best_move_uci)
        if best_move in board_before.legal_moves:
            board_best = board_before.copy()
            board_best.push(best_move)
            analysis_best = run_stockfish_analysis(board_best.fen())

    classification_dict = None
    try:
        classification = classify_move(
            eval_before=analysis_before.get("evaluation"),
            eval_after=analysis_after.get("evaluation"),
            best_eval=analysis_best.get("evaluation"),
            board_before=board_before,
            board_after=board_after,
            move=move,
            player_elo=player_elo,
            # Without the preceding move we can't tell if the opponent just erred,
            # so "miss" can't be detected here.
            opponent_made_error=False,
            move_number=board_before.fullmove_number,
        )
        classification_dict = {
            "label": classification.label,
            "delta_ep": classification.delta_ep,
            "color": classification.color,
            "icon": classification.icon,
            "description": classification.description,
        }
    except Exception:
        logger.exception("Move classification failed for %s on %s", move.uci(), board_before.fen())

    return {
        "move": move.uci(),
        "fen_before": board_before.fen(),
        "fen_after": board_after.fen(),
        "analysis": {
            "best_move": best_move_uci,
            "evaluation": analysis_after.get("evaluation"),
            "best_evaluation": analysis_best.get("evaluation"),
        },
        "classification": classification_dict,
    }


@router.post("/analyze/move", response_model=SingleMoveAnalysisResponse)
async def analyze_single_move(
    body: SingleMoveAnalysisRequest,
    current_user = Depends(move_analysis_limit)
):
    """
    Analyze a single move from a given position.
    Returns engine analysis and move classification.
    """
    try:
        board_before = chess.Board(body.fen)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid FEN")
    if not board_before.is_valid():
        raise HTTPException(status_code=400, detail="Illegal position")

    try:
        move = chess.Move.from_uci(body.move)
    except ValueError:
        raise HTTPException(status_code=400, detail=f"Invalid UCI move: {body.move}")
    if move not in board_before.legal_moves:
        raise HTTPException(status_code=400, detail=f"Illegal move: {body.move}")

    try:
        return await run_in_threadpool(
            _analyze_single_move, board_before, move, body.player_elo or 1500
        )
    except EngineUnavailableError:
        raise HTTPException(status_code=503, detail="Analysis engines are busy, try again shortly")
    except Exception:
        logger.exception("Single move analysis failed")
        raise HTTPException(status_code=500, detail="Analysis failed")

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


