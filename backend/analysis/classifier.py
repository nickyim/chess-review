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


def get_material_balance(board: Board) -> int:
    """Calculate material balance in centipawns (positive = white advantage)"""
    piece_values = {
        chess.PAWN: 100,
        chess.KNIGHT: 320,
        chess.BISHOP: 330,
        chess.ROOK: 500,
        chess.QUEEN: 900,
        chess.KING: 0
    }
    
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


def is_material_sacrifice(board_before: Board, board_after: Board, move: Move, player_elo: int = 1500) -> Tuple[bool, int]:
    """
    Check if move is a material sacrifice and return the amount
    More generous sacrifice definition for lower-rated players per Chess.com
    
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
    move_number: int = 1
) -> MoveClassification:
    """
    Classify a move based on Chess.com Classification V2 system
    Uses Expected Points Model with rating-adjusted thresholds
    
    Args:
        eval_before: Engine evaluation before the move
        eval_after: Engine evaluation after the move  
        best_eval: Engine evaluation after the best move
        board_before: Position before the move
        board_after: Position after the move
        move: The move that was played
        player_elo: Player's rating for EP calculation
        opponent_made_error: Whether opponent just made a significant error
        move_number: The move number (ply) for opening book detection
    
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
    
    # Extract centipawn helper function for main classification
    def extract_cp(evaluation: Dict[str, Any]) -> float:
        if evaluation.get('type') == 'mate':
            # Convert mate scores to very high/low cp values
            mate_value = evaluation.get('value', 0)
            if mate_value > 0:
                return 3000 - mate_value * 10  # Positive mate gets high positive cp
            else:
                return -3000 - mate_value * 10  # Negative mate gets high negative cp
        else:
            return float(evaluation.get('value', 0))
    
    cp_before = extract_cp(eval_before)
    cp_after = extract_cp(eval_after)  
    cp_best = extract_cp(best_eval)
    
    # CRITICAL FIX: Expected Points perspective
    # All evaluations should be from the perspective of the player who made the move
    # board_before.turn tells us who made the move we're analyzing
    
    player_is_white = (board_before.turn == chess.WHITE)
    
    # Convert all evaluations to the moving player's perspective
    if not player_is_white:  # Player is black
        cp_before = -cp_before
        cp_after = -cp_after  
        cp_best = -cp_best
    
    # Calculate expected points using Chess.com model
    ep_before = cp_to_ep(cp_before, player_elo)
    ep_after = cp_to_ep(cp_after, player_elo)  
    ep_best = cp_to_ep(cp_best, player_elo)
    
    # Delta EP is the loss compared to best move (Chess.com's definition)
    # Delta EP should ALWAYS be >= 0 since it represents loss compared to best
    delta_ep = max(0.0, ep_best - ep_after)
    
    # Debug: Check for impossible negative delta EP
    if ep_best < ep_after:
        print(f"WARNING: Move appears better than 'best' move! ep_best={ep_best:.3f}, ep_after={ep_after:.3f}")
        print(f"  best_eval: {best_eval}, eval_after: {eval_after}")
        print(f"  board_before turn: {board_before.turn}")
        # In this case, treat as excellent move with 0 delta
        delta_ep = 0.0
    
    # Get position status for special move detection
    status_before = get_position_status(ep_before, player_elo)
    status_after = get_position_status(ep_after, player_elo)
    status_best = get_position_status(ep_best, player_elo)
    
    # Check for material sacrifice
    is_sacrifice, material_lost = is_material_sacrifice(board_before, board_after, move, player_elo)
    
    # Special conditions
    is_great_candidate = (
        (status_before == "losing" and status_after in ["equal", "winning"]) or
        (status_before == "equal" and status_after == "winning") or
        # Find only good move in losing position
        (status_before == "losing" and ep_after > 0.4 and delta_ep <= 0.02)
    )
    
    is_miss_candidate = (
        opponent_made_error and 
        status_before == "winning" and 
        status_after in ["equal", "losing"]
    )
    
    # Chess.com Classification V2 logic
    if abs(delta_ep) < 0.001:  # Essentially 0.00
        # Best move
        if is_sacrifice and ep_after >= ep_before and not (status_before == "winning"):
            # Brilliant: good piece sacrifice, not worsening position, not already completely winning
            return MoveClassification(
                label="brilliant",
                delta_ep=delta_ep,
                color="rgba(30, 144, 255, 0.6)",  # Brilliant blue
                icon="‼",
                description=f"Brilliant sacrifice! ({material_lost/100:.1f} points)"
            )
        else:
            return MoveClassification(
                label="best", 
                delta_ep=delta_ep,
                color="rgba(34, 197, 94, 0.5)",  # Green
                icon="★",  # Star for best move
                description="Engine's top choice"
            )
    
    elif 0.001 <= delta_ep <= 0.02:  # 0.00 - 0.02 range
        if is_great_candidate:
            return MoveClassification(
                label="great",
                delta_ep=delta_ep, 
                color="rgba(59, 130, 246, 0.6)",  # Medium blue
                icon="!",
                description="Critical move that significantly improves the position"
            )
        else:
            return MoveClassification(
                label="excellent",
                delta_ep=delta_ep,
                color="rgba(34, 197, 94, 0.4)",  # Light green  
                icon="👍",  # Thumbs up for excellent moves
                description="Very strong move"
            )
    
    elif 0.02 < delta_ep <= 0.05:  # Chess.com: Good (0.02 - 0.05)
        return MoveClassification(
            label="good",
            delta_ep=delta_ep,
            color="rgba(74, 222, 128, 0.4)",  # Light green
            icon="✓",  # Checkmark up for good moves
            description="Solid move"
        )
    
    elif 0.05 < delta_ep <= 0.10:  # Chess.com: Inaccuracy (0.05 - 0.10)
        if is_miss_candidate:
            return MoveClassification(
                label="miss",
                delta_ep=delta_ep,
                color="rgba(239, 68, 68, 0.5)",   # Light red
                icon="X",
                description="Failed to capitalize on opponent's mistake"
            )
        else:
            return MoveClassification(
                label="inaccuracy", 
                delta_ep=delta_ep,
                color="rgba(251, 191, 36, 0.4)",  # Yellow
                icon="?!",
                description="Slightly inaccurate move"
            )
    
    elif 0.10 < delta_ep <= 0.20:  # Chess.com: Mistake (0.10 - 0.20)
        return MoveClassification(
            label="mistake",
            delta_ep=delta_ep,
            color="rgba(249, 115, 22, 0.5)",  # Orange
            icon="?",
            description="Poor move that worsens the position"
        )
    
    else:  # delta_ep > 0.20: Chess.com Blunder (0.20 - 1.00)
        return MoveClassification(
            label="blunder",
            delta_ep=delta_ep,
            color="rgba(239, 68, 68, 0.6)",  # Red
            icon="??",
            description=f"Serious mistake (ΔEP: {delta_ep:.2f})"
        )


def get_classification_stats(classifications: list[MoveClassification]) -> Dict[str, int]:
    """Get statistics about move classifications"""
    stats = {}
    for classification in classifications:
        label = classification.label
        stats[label] = stats.get(label, 0) + 1
    
    return stats
