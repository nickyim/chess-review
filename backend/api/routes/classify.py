"""
POST /api/classify — engine output + ratings -> move labels. No engine runs here.

This is the server-side source of truth for labels. Clients that run their own
engine (browser WebAssembly, mobile) send their engine output and get labels
back, so labelling logic lives in exactly one place.
"""

from typing import Any, Dict, List, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, model_validator

from analysis.labelling import (
    CLASSIFIER_VERSION, DEFAULT_ELO, classification_to_dict, classify_game, classify_single_move,
)
from core.config import settings
from core.rate_limit import per_user_limit

router = APIRouter()

classify_limit = per_user_limit(settings.RATE_LIMIT_CLASSIFY_PER_MIN, bucket="classify")

MAX_MOVES = 600


class Evaluation(BaseModel):
    type: Literal["cp", "mate"]
    value: int
    winner: Optional[Literal["white", "black"]] = None


class EngineLine(BaseModel):
    move: str = Field(..., min_length=4, max_length=5)
    evaluation: Evaluation


class EngineBefore(BaseModel):
    """Engine output for the position before the move (ideally MultiPV 2)."""
    evaluation: Evaluation
    best_move: Optional[str] = Field(None, min_length=4, max_length=5)
    lines: List[EngineLine] = Field(default_factory=list, max_length=5)


class EngineAfter(BaseModel):
    evaluation: Evaluation


class MoveToClassify(BaseModel):
    fen_before: str = Field(..., max_length=100)
    move: str = Field(..., min_length=4, max_length=5, description="UCI, e.g. e2e4")
    before: EngineBefore
    after: EngineAfter
    player_elo: Optional[int] = Field(None, ge=100, le=3500, description="Mover's rating")


class ClassifyRequest(BaseModel):
    """Either a list of individual moves, or a whole game's engine data
    (the analyses.engine_data format, see analysis/labelling.py)."""
    moves: Optional[List[MoveToClassify]] = Field(None, max_length=MAX_MOVES)
    engine_data: Optional[Dict[str, Any]] = None
    player_elo: Optional[int] = Field(None, ge=100, le=3500, description="Default/override rating")

    @model_validator(mode="after")
    def exactly_one(self):
        if (self.moves is None) == (self.engine_data is None):
            raise ValueError("Provide exactly one of `moves` or `engine_data`")
        return self


@router.post("")
def classify(body: ClassifyRequest, current_user=Depends(classify_limit)):
    if body.engine_data is not None:
        positions = body.engine_data.get("positions")
        if not isinstance(positions, list) or not positions or len(positions) > MAX_MOVES + 1:
            raise HTTPException(status_code=422, detail="engine_data.positions must be a non-empty list")
        try:
            return {"classifier_version": CLASSIFIER_VERSION,
                    "analysis": classify_game(body.engine_data, body.player_elo)}
        except (KeyError, TypeError, ValueError) as e:
            raise HTTPException(status_code=422, detail=f"Malformed engine_data: {e}")

    results = []
    for item in body.moves or []:
        try:
            c = classify_single_move(
                item.fen_before, item.move,
                item.before.model_dump(exclude_none=True), item.after.model_dump(exclude_none=True),
                player_elo=item.player_elo or body.player_elo or DEFAULT_ELO,
            )
            results.append({"classification": classification_to_dict(c)})
        except ValueError as e:
            results.append({"classification": None, "error": str(e)})
    return {"classifier_version": CLASSIFIER_VERSION, "results": results}
