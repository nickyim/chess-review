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

from db.models import Analysis, AnalysisJob, Game
from core.auth import get_current_user
from db.database import get_db
from db.crud import (
    get_user_games,
    save_game,
    get_game_by_id,
    save_analysis
)
from analysis.run import run_analysis, validate_pgn
from core.config import settings
from core.rate_limit import per_user_limit
from engine.stockfish_runner import EngineUnavailableError
from analysis.labelling import CLASSIFIER_VERSION, classify_game, classify_single_move, classification_to_dict
from jobs.queue import PRIORITY_USER, TooManyActiveJobs, get_queue

logger = logging.getLogger(__name__)

router = APIRouter()

# A long real game is ~10-20KB of PGN; this just stops abuse.
MAX_PGN_CHARS = 50_000
MAX_FEN_CHARS = 100

move_analysis_limit = per_user_limit(settings.RATE_LIMIT_MOVE_ANALYSIS_PER_MIN, bucket="move_analysis")
game_analysis_limit = per_user_limit(settings.RATE_LIMIT_GAME_ANALYSIS_PER_MIN, bucket="game_analysis")

# ----------------------
# Schemas
# ----------------------
class GameCreate(BaseModel):
    pgn: Optional[str] = Field(None, max_length=MAX_PGN_CHARS, description="PGN of the chess game")
    fen: Optional[str] = Field(None, max_length=MAX_FEN_CHARS, description="FEN of a key/final position")
    url: Optional[str] = Field(None, description="Source URL (e.g., chess.com)")
    player_elo: Optional[int] = Field(None, ge=100, le=3500, description="Rating override for both players; if omitted, each side uses its PGN rating (WhiteElo/BlackElo), else 1500")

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


class JobOut(BaseModel):
    status: str
    progress_session_id: str
    error: Optional[str] = None


class GameDetailOut(BaseModel):
    id: int
    fen: Optional[str] = None
    pgn: Optional[str] = None
    url: Optional[str] = None
    created_at: Optional[datetime] = None
    analysis: Optional[dict] = None
    # Labels were just recomputed with newer classifier rules (beta-only UI note).
    relabelled: bool = False
    # Analysis predates stored engine output: can't be re-labelled; offer "Re-analyze".
    outdated_format: bool = False
    # Latest analysis job for this game (queued/running/failed), if any.
    job: Optional[JobOut] = None

class AnalyzeRequest(BaseModel):
    pgn: Optional[str] = Field(None, max_length=MAX_PGN_CHARS)
    fen: Optional[str] = Field(None, max_length=MAX_FEN_CHARS)
    url: Optional[str] = None
    player_elo: Optional[int] = Field(None, ge=100, le=3500, description="Rating override for both players; if omitted, each side uses its PGN rating (WhiteElo/BlackElo), else 1500")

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


@router.get("/{game_id}", response_model=GameDetailOut)
async def get_game(
    game_id: int,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user)
):
    """The owner's game with its latest analysis. Owner only: other users' games
    return 404. Opening a game whose labels are outdated re-labels it (a write),
    which therefore only ever happens on the owner's authenticated request."""
    game = (
        db.query(Game)
        .options(joinedload(Game.analyses))
        .filter(Game.id == game_id, Game.user_id == current_user.id)
        .first()
    )

    # Other users' games look exactly like missing ones (don't reveal existence).
    if not game:
        raise HTTPException(status_code=404, detail="Game not found")

    latest = max(game.analyses, key=lambda a: (a.created_at, a.id)) if game.analyses else None
    analysis_data = None
    relabelled = False
    outdated_format = False
    if latest is not None:
        raw = latest.data
        if isinstance(raw, str):
            try:
                raw = json.loads(raw)
            except json.JSONDecodeError:
                raw = None
        analysis_data = raw if isinstance(raw, dict) else None

        if latest.engine_data:
            if latest.classifier_version != CLASSIFIER_VERSION:
                # Rules changed since this game was labelled: recompute labels from
                # the stored engine output (no Stockfish) and save them.
                analysis_data = classify_game(latest.engine_data, latest.rating_override)
                latest.data = analysis_data
                latest.classifier_version = CLASSIFIER_VERSION
                db.commit()
                relabelled = True
        elif analysis_data and analysis_data.get("type") == "pgn_comprehensive":
            outdated_format = True

    job = (
        db.query(AnalysisJob)
        .filter(AnalysisJob.game_id == game.id)
        .order_by(AnalysisJob.created_at.desc(), AnalysisJob.id.desc())
        .first()
    )
    job_out = None
    if job and job.status != "done":
        job_out = JobOut(status=job.status, progress_session_id=job.public_id,
                         error=job.error if job.status == "failed" else None)

    return GameDetailOut(
        id=game.id,
        fen=game.fen,
        pgn=game.pgn,
        url=game.url,
        created_at=game.created_at,
        analysis=analysis_data,
        relabelled=relabelled,
        outdated_format=outdated_format,
        job=job_out,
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
            player_elo=body.player_elo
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


def _enqueue_or_429(db: Session, game_id: int, user_id: int, rating_override: Optional[int]) -> AnalysisJob:
    try:
        return get_queue().enqueue(db, game_id, user_id, priority=PRIORITY_USER, rating_override=rating_override)
    except TooManyActiveJobs:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=(
                f"You already have {settings.ANALYSIS_MAX_ACTIVE_JOBS_PER_USER} analyses in progress. "
                "Wait for one to finish before starting another."
            ),
        )


@router.post("/analyze/comprehensive")
async def analyze_pgn_comprehensive(
    body: GameCreate,
    db: Session = Depends(get_db),
    current_user = Depends(game_analysis_limit)
):
    """
    Queue a full-game analysis. Returns immediately; a worker process does the
    engine work. `progress_session_id` is the job's id for the progress stream.
    """
    if not body.pgn:
        raise HTTPException(status_code=400, detail="PGN is required for comprehensive analysis")
    try:
        validate_pgn(body.pgn)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    def create() -> Dict[str, Any]:
        # Game and job are saved in one transaction.
        game = Game(user_id=current_user.id, pgn=body.pgn, fen=body.fen, url=body.url)
        db.add(game)
        db.flush()
        job = _enqueue_or_429(db, game.id, current_user.id, body.player_elo)
        db.commit()
        return {"game_id": game.id, "progress_session_id": job.public_id}

    created = await run_in_threadpool(create)
    return {**created, "message": "Analysis queued. Use the progress endpoint to track status."}


@router.post("/{game_id}/analyze")
async def reanalyze_game(
    game_id: int,
    db: Session = Depends(get_db),
    current_user = Depends(game_analysis_limit)
):
    """Queue a new full analysis of an existing game (Retry after a failure, or
    Re-analyze an old-format analysis). Owner only."""
    game = get_game_by_id(db, game_id)
    if not game or game.user_id != current_user.id:
        raise HTTPException(status_code=404, detail="Game not found")
    if not game.pgn:
        raise HTTPException(status_code=400, detail="Only PGN games can be re-analyzed")
    latest = (
        db.query(Analysis).filter(Analysis.game_id == game_id)
        .order_by(Analysis.created_at.desc(), Analysis.id.desc()).first()
    )

    def create() -> Dict[str, Any]:
        job = _enqueue_or_429(db, game.id, current_user.id, latest.rating_override if latest else None)
        db.commit()
        return {"game_id": game.id, "progress_session_id": job.public_id}

    return await run_in_threadpool(create)


def _progress_event(job: Dict[str, Any]) -> Dict[str, Any]:
    """Progress event in the shape the frontend has always read
    (current/total/percentage/description/completed), plus job status fields."""
    status_ = job["status"]
    total = job["progress_total"] or 0
    current = job["progress_done"] or 0
    if status_ == "done":
        total = total or 1
        current = total
    descriptions = {
        "queued": "Waiting for an analysis engine...",
        "running": "Analyzing positions",
        "done": "Analysis complete",
        "failed": "Analysis failed",
    }
    return {
        "status": status_,
        "game_id": job["game_id"],
        "current": current,
        "total": total,
        "percentage": int(current / total * 100) if total else 0,
        "description": descriptions.get(status_, status_),
        "completed": status_ == "done",
        "queue_position": job.get("queue_position"),
        "failure": job.get("error") if status_ == "failed" else None,
    }


@router.get("/progress/{session_id}")
async def stream_analysis_progress(session_id: str, current_user=Depends(get_current_user)):
    """
    Server-Sent Events: job progress read from the database every 500 ms, so it
    works no matter which API process or worker handles the job. Ends when the
    job is done or failed.

    Owner only. Browsers' EventSource can't send an Authorization header, so the
    frontend reads this stream with fetch() instead (see lib/analysisJobs.ts).
    """
    queue = get_queue()

    first = await run_in_threadpool(queue.status, session_id)
    # Unknown jobs and other users' jobs are indistinguishable.
    if not first or first.get("user_id") != current_user.id:
        raise HTTPException(status_code=404, detail="Session not found")

    async def generate():
        job = first
        while True:
            if job is None:
                job = await run_in_threadpool(queue.status, session_id)
            if not job:
                yield f"data: {json.dumps({'error': 'Session not found'})}\n\n"
                break
            yield f"data: {json.dumps(_progress_event(job))}\n\n"
            if job["status"] in ("done", "failed"):
                break
            await asyncio.sleep(0.5)
            job = None  # re-read on the next iteration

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
    player_elo: Optional[int] = Field(None, ge=100, le=3500, description="Mover rating for classification; defaults to 1500")

class SingleMoveAnalysisResponse(BaseModel):
    move: str
    fen_before: str
    fen_after: str
    analysis: Dict[str, Any]
    classification: Optional[Dict[str, Any]] = None


def _analyze_single_move(board_before: chess.Board, move: chess.Move, player_elo: int) -> Dict[str, Any]:
    """Blocking engine work for /analyze/move; runs in a worker thread."""
    from engine.stockfish_runner import analyze_position

    board_after = board_before.copy()
    board_after.push(move)

    # One MultiPV-2 search before the move gives the best move, the value of
    # best play, and the second-best line (for "only good move" detection).
    analysis_before = analyze_position(board_before.fen(), multipv=2)
    best_move_uci = analysis_before.get("best_move")
    analysis_after = analyze_position(board_after.fen(), multipv=1)

    classification_dict = None
    try:
        # Same pure labelling function as full-game analysis and /api/classify.
        classification = classify_single_move(
            board_before.fen(), move.uci(), analysis_before, analysis_after,
            player_elo=player_elo,
            # Without the preceding move we can't tell if the opponent just erred,
            # so "miss" can't be detected here.
            opponent_made_error=False,
        )
        classification_dict = classification_to_dict(classification)
    except Exception:
        logger.exception("Move classification failed for %s on %s", move.uci(), board_before.fen())

    return {
        "move": move.uci(),
        "fen_before": board_before.fen(),
        "fen_after": board_after.fen(),
        "analysis": {
            "best_move": best_move_uci,
            "evaluation": analysis_after.get("evaluation"),
            "best_evaluation": analysis_before.get("evaluation"),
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


