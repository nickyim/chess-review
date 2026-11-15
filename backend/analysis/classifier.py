"""
Move classification system based on expected points model
Mimics Chess.com's move evaluation system
"""

import math
from typing import Dict, Optional, Tuple, Any
from dataclasses import dataclass
from chess import Board, Move
import chess


@dataclass
class MoveClassification:
    """Classification result for a move"""
    label: str
    delta_ep: float
    color: str  # For UI highlighting
    icon: str   # For UI display
    description: str


# Expected-points thresholds (Chess.com's published bands).
EXCELLENT_MAX_LOSS = 0.02

# "Only good move" (Great): the best alternative must lose at least this many
# expected points versus the best move. 0.15 sits in the middle of Chess.com's
# Mistake band (0.10-0.20), i.e. every other move would be a clear mistake.
GREAT_ONLY_MOVE_GAP = 0.15

_STATUS_RANK = {"losing": 0, "equal": 1, "winning": 2}
_LABEL_SEVERITY = {
    "brilliant": 0, "great": 0, "best": 0, "excellent": 1, "good": 2,
    "book": 0, "inaccuracy": 3, "miss": 3, "mistake": 4, "blunder": 5,
}


def cp_to_ep(cp: float, elo: int = 1500) -> float:
    """
    Convert centipawn evaluation to expected points (0-1 scale)
    Based on Chess.com's Expected Points Model
    
    Args:
        cp: Centipawn evaluation (positive = white advantage)
        elo: Player rating for adjustment (default 1500)
    
    Returns:
        Expected points from white's perspective (0.5 = equal, 1.0 = white wins)
    """
    # Chess.com's formula uses rating-adjusted scaling
    # Higher rated players need larger eval differences to change win probability
    if elo >= 2400:
        k = 0.0025
    elif elo >= 2000:
        k = 0.003
    elif elo >= 1600:
        k = 0.004
    elif elo >= 1200:
        k = 0.005
    else:
        k = 0.006
    
    return 1.0 / (1.0 + math.exp(-k * cp))


MATE_CP = 3000  # centipawn stand-in for a forced mate (EP ~ 1.0 / 0.0 at any rating)


def eval_to_mover_cp(evaluation: Dict[str, Any], mover_is_white: bool) -> float:
    """White-POV evaluation dict -> centipawns from the mover's point of view.

    Mates map to +/-MATE_CP (minus a little per move so faster mates rank
    higher); an already-delivered checkmate uses its `winner` field.
    """
    if evaluation.get("type") == "mate":
        value = evaluation.get("value", 0)
        if value == 0:
            winner = evaluation.get("winner")
            white_cp = MATE_CP if winner == "white" else -MATE_CP
        elif value > 0:
            white_cp = MATE_CP - value * 10
        else:
            white_cp = -MATE_CP - value * 10
    else:
        white_cp = float(evaluation.get("value", 0))
    return white_cp if mover_is_white else -white_cp


def is_mate_against(evaluation: Optional[Dict[str, Any]], mover_is_white: bool) -> bool:
    """True if the evaluation is a forced mate against the mover."""
    if not evaluation or evaluation.get("type") != "mate":
        return False
    return eval_to_mover_cp(evaluation, mover_is_white) < 0


def get_material_balance(board: Board) -> int:
    """Calculate material balance in centipawns (positive = white advantage)"""
    piece_values = PIECE_VALUES

    white_material = 0
    black_material = 0
    
    for square in chess.SQUARES:
        piece = board.piece_at(square)
        if piece:
            value = piece_values[piece.piece_type]
            if piece.color == chess.WHITE:
                white_material += value
            else:
                black_material += value
    
    return white_material - black_material


PIECE_VALUES = {
    chess.PAWN: 100,
    chess.KNIGHT: 320,
    chess.BISHOP: 330,
    chess.ROOK: 500,
    chess.QUEEN: 900,
    chess.KING: 0,
}

# Large value used for a capture of the king during exchange evaluation; it
# just means "that capture is never actually allowed".
_KING_VALUE_SEE = 20000


def _see_value(piece_type: int) -> int:
    return _KING_VALUE_SEE if piece_type == chess.KING else PIECE_VALUES[piece_type]


def static_exchange(board: Board, square: int, side: bool) -> int:
    """Material `side` can win by starting a capture sequence on `square`.

    Classic swap-off: each side recaptures with its least valuable attacker and
    may stop whenever continuing would lose material. Pins are ignored (cheap
    approximation); x-ray attackers are found because pieces are removed from
    a scratch board as they capture. Returns >= 0 (side can always decline).
    """
    target = board.piece_at(square)
    if target is None or target.color == side:
        return 0

    scratch = board.copy(stack=False)
    attackers = scratch.attackers(side, square)
    if not attackers:
        return 0
    attacker_sq = min(attackers, key=lambda sq: _see_value(scratch.piece_type_at(sq)))
    attacker = scratch.piece_at(attacker_sq)

    captured_value = _see_value(target.piece_type)
    if attacker.piece_type == chess.KING and scratch.attackers(not side, square):
        return 0  # the king may not capture onto a defended square

    scratch.remove_piece_at(attacker_sq)
    scratch.set_piece_at(square, attacker)
    gain = captured_value - static_exchange(scratch, square, not side)
    return max(0, gain)


def capture_exchange_result(board_before: Board, move: Move) -> int:
    """Net material the mover gains from a capture after best recaptures (can be < 0)."""
    captured = board_before.piece_at(move.to_square)
    if captured is None:
        if board_before.is_en_passant(move):
            captured_value = PIECE_VALUES[chess.PAWN]
        else:
            return 0
    else:
        captured_value = PIECE_VALUES[captured.piece_type]
    after = board_before.copy(stack=False)
    after.push(move)
    return captured_value - static_exchange(after, move.to_square, after.turn)


def is_free_capture(board_before: Board, move: Move) -> bool:
    """True if the move wins material outright: the opponent can't recapture
    without losing more. Taking free material is obvious, so it shouldn't
    count as a "Great" (only-move) find."""
    if not board_before.is_capture(move):
        return False
    return capture_exchange_result(board_before, move) > 0


def hanging_material(board: Board, color: bool) -> int:
    """Largest amount of `color`'s non-pawn material the side to move can win
    by a legal capture right now (static exchange). Kings are excluded."""
    if board.turn == color:
        return 0
    worst = 0
    for square in chess.SquareSet(board.occupied_co[color]):
        piece_type = board.piece_type_at(square)
        if piece_type in (chess.PAWN, chess.KING):
            continue
        # Only count captures the opponent can legally make.
        if not any(m.to_square == square for m in board.generate_legal_captures(to_mask=chess.BB_SQUARES[square])):
            continue
        worst = max(worst, static_exchange(board, square, board.turn))
    return worst


def is_material_sacrifice(board_before: Board, board_after: Board, move: Move, player_elo: int = 1500) -> Tuple[bool, int]:
    """
    Check if move is a material sacrifice and return the amount
    More generous sacrifice definition for lower-rated players per Chess.com

    Material counts as sacrificed if it is lost on the move itself, or if the
    move leaves a piece en prise (opponent wins it by static exchange). Material
    captured by the move is netted out, so ordinary trades aren't sacrifices.

    Returns:
        (is_sacrifice, material_lost): material_lost in centipawns
    """
    material_before = get_material_balance(board_before)
    material_after = get_material_balance(board_after)

    # If it's white's move, a decrease in material balance means white sacrificed
    # If it's black's move, an increase means black sacrificed
    if board_before.turn == chess.WHITE:
        material_lost = material_before - material_after
    else:
        material_lost = material_after - material_before

    # Pieces left en prise: only meaningful when it's the opponent's turn on
    # board_after (callers may pass a later position, e.g. after a recapture).
    mover = board_before.turn
    if board_after.turn != mover:
        left_hanging = hanging_material(board_after, mover)
        # material_lost is negative when the move captured something.
        material_lost = max(material_lost, left_hanging + min(0, material_lost))
    
    # Adjust sacrifice threshold based on rating (more generous for lower rated)
    if player_elo >= 2000:
        threshold = 300  # Require at least minor piece sacrifice
    elif player_elo >= 1500:
        threshold = 250  # Slightly more generous
    else:
        threshold = 200  # Most generous (even pawn sacrifice can be brilliant)
    
    is_sacrifice = material_lost >= threshold
    
    return is_sacrifice, max(0, material_lost)


def get_position_status(ep: float, player_elo: int = 1500) -> str:
    """
    Determine position status (winning/equal/losing) based on expected points
    Thresholds adjust based on player rating per Chess.com model
    """
    # Stronger players need more advantage to be considered "winning"
    if player_elo >= 2000:
        winning_threshold = 0.75
        losing_threshold = 0.25
    elif player_elo >= 1500:
        winning_threshold = 0.7
        losing_threshold = 0.3
    else:
        winning_threshold = 0.65
        losing_threshold = 0.35
    
    if ep >= winning_threshold:
        return "winning"
    elif ep <= losing_threshold:
        return "losing"
    else:
        return "equal"


def classify_move(
    eval_before: Optional[Dict[str, Any]],
    eval_after: Optional[Dict[str, Any]], 
    best_eval: Optional[Dict[str, Any]],
    board_before: Board,
    board_after: Board,
    move: Move,
    player_elo: int = 1500,
    opponent_made_error: bool = False,
    move_number: int = 1,
    best_move_uci: Optional[str] = None,
    second_best_eval: Optional[Dict[str, Any]] = None,
) -> MoveClassification:
    """
    Classify a move based on Chess.com Classification V2 system
    Uses Expected Points Model with rating-adjusted thresholds
    
    Args:
        eval_before: Engine evaluation before the move
        eval_after: Engine evaluation after the move  
        best_eval: Engine evaluation of the best line from the position before the move
        board_before: Position before the move
        board_after: Position after the move
        move: The move that was played
        player_elo: Player's rating for EP calculation
        opponent_made_error: Whether opponent just made a significant error
        move_number: The move number (ply) for opening book detection
        best_move_uci: The engine's top move (UCI) in the position before the move
        second_best_eval: Evaluation of the engine's second-best line (MultiPV 2),
            used to detect "only good move" Great moves and to judge Brilliant
    
    Returns:
        MoveClassification with label, delta_ep, color, icon, and description
    """
    
    # Handle missing evaluations - try to classify with available data
    if not eval_before or not eval_after or not best_eval:
        # Extract centipawn helper function
        def extract_cp(evaluation: Dict[str, Any]) -> float:
            if evaluation and evaluation.get('type') == 'mate':
                mate_value = evaluation.get('value', 0)
                if mate_value > 0:
                    return 3000 - mate_value * 10
                else:
                    return -3000 - mate_value * 10
            else:
                return float(evaluation.get('value', 0)) if evaluation else 0
        
        # If we have enough data for some analysis
        if eval_before and eval_after:
            # Simple classification based on evaluation change
            cp_before = extract_cp(eval_before)
            cp_after = extract_cp(eval_after)
            
            if board_before.turn == chess.BLACK:
                cp_before = -cp_before
                cp_after = -cp_after
            
            # Check if evaluation got significantly worse (blunder in opening)
            eval_change = cp_after - cp_before
            
            # Be more lenient for very early moves (first 6 plies)
            if move_number <= 6:
                if eval_change < -400:  # Only very serious mistakes in first 6 moves
                    return MoveClassification(
                        label="blunder",
                        delta_ep=0.3,  # Approximate
                        color="rgba(239, 68, 68, 0.6)",  # Red
                        icon="??",
                        description=f"Serious opening mistake (move {move_number})"
                    )
                elif eval_change < -200:  # More lenient threshold for early inaccuracy
                    return MoveClassification(
                        label="inaccuracy",
                        delta_ep=0.08,  # Approximate
                        color="rgba(251, 191, 36, 0.4)",  # Yellow
                        icon="?!",
                        description=f"Inaccurate opening move (move {move_number})"
                    )
            else:
                # Standard thresholds for moves after 6
                if eval_change < -300:  # Lost 3+ pawns worth
                    return MoveClassification(
                        label="blunder",
                        delta_ep=0.3,  # Approximate
                        color="rgba(239, 68, 68, 0.6)",  # Red
                        icon="??",
                        description="Serious opening mistake"
                    )
                elif eval_change < -100:  # Lost 1+ pawn worth
                    return MoveClassification(
                        label="inaccuracy",
                        delta_ep=0.08,  # Approximate
                        color="rgba(251, 191, 36, 0.4)",  # Yellow
                        icon="?!",
                        description="Inaccurate opening move"
                    )
        
        # Default to book move for early game (more generous for first 8 moves)
        if move_number <= 8:
            return MoveClassification(
                label="book",
                delta_ep=0.0,
                color="rgba(128, 128, 128, 0.3)",  # Gray
                icon="📖",
                description=f"Opening book move (move {move_number})"
            )
        else:
            # For later moves without evaluation, classify as unknown
            return MoveClassification(
                label="unknown",
                delta_ep=0.0,
                color="rgba(128, 128, 128, 0.3)",  # Gray
                icon="?",
                description="Could not analyze move"
            )
    
    player_is_white = (board_before.turn == chess.WHITE)

    # All evaluations converted to the mover's point of view (EP: 1.0 = mover wins).
    cp_before = eval_to_mover_cp(eval_before, player_is_white)
    cp_after = eval_to_mover_cp(eval_after, player_is_white)
    cp_best = eval_to_mover_cp(best_eval, player_is_white)

    ep_before = cp_to_ep(cp_before, player_elo)
    ep_after = cp_to_ep(cp_after, player_elo)
    ep_best = cp_to_ep(cp_best, player_elo)

    # Delta EP is the loss compared to the best move (Chess.com's definition).
    # Playing the engine's top move is a 0.00 loss by definition; otherwise
    # small search noise can make the "after" eval slightly better than best.
    played_engine_move = best_move_uci is not None and move.uci() == best_move_uci
    delta_ep = 0.0 if played_engine_move else max(0.0, ep_best - ep_after)

    status_before = get_position_status(ep_before, player_elo)
    status_after = get_position_status(ep_after, player_elo)
    status_best = get_position_status(ep_best, player_elo)

    # Second-best alternative (only available when the engine ran with MultiPV >= 2).
    ep_second = None
    status_second = None
    if second_best_eval:
        ep_second = cp_to_ep(eval_to_mover_cp(second_best_eval, player_is_white), player_elo)
        status_second = get_position_status(ep_second, player_elo)

    is_sacrifice, material_lost = is_material_sacrifice(board_before, board_after, move, player_elo)

    # --- Special classifications -------------------------------------------
    # Only consider them for best / near-best moves (Chess.com: Brilliant and
    # Great moves "are always the best or nearly best move").
    near_best = delta_ep <= EXCELLENT_MAX_LOSS

    # Brilliant: a good piece sacrifice; not worse afterwards; and the player
    # would not have been completely winning anyway (judged by the best
    # alternative to the played move when we have it).
    alternative_status = status_second if status_second is not None else status_before
    if near_best and is_sacrifice and status_after != "losing" and alternative_status != "winning":
        return MoveClassification(
            label="brilliant",
            delta_ep=delta_ep,
            color="rgba(30, 144, 255, 0.6)",
            icon="‼",
            description=f"Brilliant sacrifice! ({material_lost/100:.1f} points)"
        )

    # Great: critical to the outcome of the game.
    #  (a) The only good move: the best alternative loses at least
    #      GREAT_ONLY_MOVE_GAP expected points AND drops the position into a
    #      worse category (e.g. equal -> losing). Both are required so that a
    #      big-but-irrelevant gap in an already decided position doesn't count.
    #  (b) A turnaround: losing -> equal/winning, or equal -> winning.
    # Grabbing free material (a capture the opponent can't recapture without
    # losing more) is obvious, so it isn't Great even if it's the only move.
    only_good_move = (
        ep_second is not None
        and ep_best - ep_second >= GREAT_ONLY_MOVE_GAP
        and _STATUS_RANK[status_second] < _STATUS_RANK[status_best]
    )
    turnaround = (
        (status_before == "losing" and status_after in ("equal", "winning")) or
        (status_before == "equal" and status_after == "winning")
    )
    if near_best and (only_good_move or turnaround) and not is_free_capture(board_before, move):
        return MoveClassification(
            label="great",
            delta_ep=delta_ep,
            color="rgba(59, 130, 246, 0.6)",
            icon="!",
            description="Critical move: the only good move in the position" if only_good_move
            else "Critical move that significantly improves the position"
        )

    is_miss_candidate = (
        opponent_made_error and
        status_before == "winning" and
        status_after in ["equal", "losing"]
    )

    # --- Expected-points bands (Chess.com: Best 0, Excellent <=0.02, Good <=0.05,
    #     Inaccuracy <=0.10, Mistake <=0.20, Blunder above) ----------------------
    if delta_ep < 0.001:
        classification = MoveClassification(
            label="best",
            delta_ep=delta_ep,
            color="rgba(34, 197, 94, 0.5)",
            icon="★",
            description="Engine's top choice"
        )
    elif delta_ep <= EXCELLENT_MAX_LOSS:
        classification = MoveClassification(
            label="excellent",
            delta_ep=delta_ep,
            color="rgba(34, 197, 94, 0.4)",
            icon="👍",
            description="Very strong move"
        )
    elif delta_ep <= 0.05:
        classification = MoveClassification(
            label="good",
            delta_ep=delta_ep,
            color="rgba(74, 222, 128, 0.4)",
            icon="✓",
            description="Solid move"
        )
    elif delta_ep <= 0.10:
        if is_miss_candidate:
            classification = MoveClassification(
                label="miss",
                delta_ep=delta_ep,
                color="rgba(239, 68, 68, 0.5)",
                icon="X",
                description="Failed to capitalize on opponent's mistake"
            )
        else:
            classification = MoveClassification(
                label="inaccuracy",
                delta_ep=delta_ep,
                color="rgba(251, 191, 36, 0.4)",
                icon="?!",
                description="Slightly inaccurate move"
            )
    elif delta_ep <= 0.20:
        classification = MoveClassification(
            label="mistake",
            delta_ep=delta_ep,
            color="rgba(249, 115, 22, 0.5)",
            icon="?",
            description="Poor move that worsens the position"
        )
    else:
        classification = MoveClassification(
            label="blunder",
            delta_ep=delta_ep,
            color="rgba(239, 68, 68, 0.6)",
            icon="??",
            description=f"Serious mistake (ΔEP: {delta_ep:.2f})"
        )

    # Allowing a forced mate that wasn't there with best play is never better
    # than a Mistake, even when the position was already lost (expected points
    # barely move between "lost" and "getting mated", but the game outcome does).
    if (
        not played_engine_move
        and is_mate_against(eval_after, player_is_white)
        and not is_mate_against(best_eval, player_is_white)
        and _LABEL_SEVERITY.get(classification.label, 0) < _LABEL_SEVERITY["mistake"]
    ):
        classification = MoveClassification(
            label="mistake",
            delta_ep=delta_ep,
            color="rgba(249, 115, 22, 0.5)",
            icon="?",
            description="Allows a forced mate"
        )

    return classification


def get_classification_stats(classifications: list[MoveClassification]) -> Dict[str, int]:
    """Get statistics about move classifications"""
    stats = {}
    for classification in classifications:
        label = classification.label
        stats[label] = stats.get(label, 0) + 1
    
    return stats
