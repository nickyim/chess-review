import chess
import chess.pgn
import io
from concurrent.futures import ThreadPoolExecutor, as_completed
from engine.stockfish_runner import run_stockfish_analysis, analyze_position, engine_pool, EngineUnavailableError
from analysis.classifier import classify_move, MoveClassification
from core.progress import progress_tracker
from typing import List, Dict, Any, Optional


# --- Parsing helpers ---
def parse_pgn(pgn: str) -> chess.Board:
    """Parses a PGN string and returns the final board position."""
    game = chess.pgn.read_game(io.StringIO(pgn))
    if not game:
        raise ValueError("Invalid PGN format")
    return game.end().board() if game.end() else game.board()


def parse_fen(fen: str) -> chess.Board:
    """Parses a FEN string and returns a board object."""
    try:
        return chess.Board(fen)
    except Exception as e:
        raise ValueError(f"Invalid FEN: {str(e)}")


# --- PGN position extraction ---
def extract_pgn_positions(pgn: str) -> List[Dict[str, Any]]:
    """
    Extracts all positions from a PGN game.
    Returns a list of positions with their metadata.
    """
    try:
        game = chess.pgn.read_game(io.StringIO(pgn))
        if not game:
            raise ValueError("Invalid PGN format")
        
        positions = []
        board = game.board()
        move_number = 1
        
        # Add starting position
        positions.append({
            "ply": 0,
            "move_number": move_number,
            "side_to_move": "white",
            "fen": board.fen(),
            "san_move": None,  # No move for starting position
            "uci_move": None
        })
        
        # Process each move
        ply = 0
        for move in game.mainline_moves():
            ply += 1
            side_to_move = "white" if ply % 2 == 1 else "black"
            
            # Store move info before making the move
            san_move = board.san(move)
            uci_move = move.uci()
            
            # Make the move
            board.push(move)
            
            positions.append({
                "ply": ply,
                "move_number": (ply + 1) // 2 if ply % 2 == 1 else ply // 2,
                "side_to_move": "white" if board.turn else "black",  # Side to move AFTER the move
                "fen": board.fen(),
                "san_move": san_move,
                "uci_move": uci_move
            })
        
        return positions
        
    except Exception as e:
        raise ValueError(f"Failed to extract PGN positions: {str(e)}")


# --- Analysis helpers ---
def detect_opponent_error(eval_before: Dict[str, Any], eval_after: Dict[str, Any], player_elo: int, move_number: int) -> bool:
    """
    Sophisticated opponent error detection based on multiple factors:
    1. Magnitude of evaluation swing
    2. Player rating (stronger players need bigger swings to be "errors")  
    3. Game phase (opening vs middlegame vs endgame)
    4. Position type (tactical vs positional)
    5. Evaluation type (centipawns vs mate)
    
    Args:
        eval_before: Previous evaluation 
        eval_after: Current evaluation
        player_elo: Player rating for threshold adjustment
        move_number: Current move number for game phase detection
        
    Returns:
        True if opponent likely made a significant error
    """
    def extract_cp_value(evaluation: Dict[str, Any]) -> float:
        if evaluation.get('type') == 'mate':
            mate_value = evaluation.get('value', 0)
            # Convert mate to very high/low cp (but not infinite to allow comparison)
            if mate_value > 0:
                return 2000 - abs(mate_value) * 50  # Mate in X moves
            else:
                return -2000 + abs(mate_value) * 50
        else:
            return float(evaluation.get('value', 0))
    
    cp_before = extract_cp_value(eval_before)
    cp_after = extract_cp_value(eval_after)
    
    # Calculate evaluation swing (positive = evaluation improved for current player)
    eval_swing = cp_after - cp_before
    
    # Determine game phase for context
    if move_number <= 12:
        game_phase = "opening"
    elif move_number <= 30:
        game_phase = "middlegame" 
    else:
        game_phase = "endgame"
    
    # Rating-adjusted thresholds (stronger players need bigger swings)
    if player_elo >= 2200:
        base_threshold = 150  # Expert level
    elif player_elo >= 1800:
        base_threshold = 120  # Advanced
    elif player_elo >= 1400:
        base_threshold = 100  # Intermediate  
    else:
        base_threshold = 80   # Beginner
    
    # Game phase adjustments
    phase_multiplier = {
        "opening": 0.8,     # Smaller swings matter in opening
        "middlegame": 1.0,  # Standard threshold
        "endgame": 1.2      # Need bigger swings in endgame (often forced)
    }
    
    threshold = base_threshold * phase_multiplier[game_phase]
    
    # Additional sophisticated checks
    
    # 1. Mate threat changes - very significant
    mate_before = eval_before.get('type') == 'mate'
    mate_after = eval_after.get('type') == 'mate'
    
    if mate_before != mate_after:
        # Transition between mate and non-mate is always significant
        if mate_before and not mate_after:
            # Lost forced mate - definitely an error
            return True
        elif not mate_before and mate_after:
            # Allowed forced mate - likely an error
            return eval_swing < -threshold * 0.5  # Lower bar for allowing mate
    
    # 2. Large evaluation swings
    if abs(eval_swing) >= threshold:
        return True
    
    # 3. Positional judgment - consecutive evaluation drops
    # (Would need move history to implement fully - placeholder for future)
    
    # 4. Tactical detection - very large single-move swings usually indicate tactical errors
    if abs(eval_swing) >= 300:  # 3+ pawns is almost always tactical
        return True
    
    # 5. Endgame precision - stricter standards in simplified positions  
    if game_phase == "endgame" and abs(eval_swing) >= 80:
        return True
    
    # 6. Opening principles - going from equal to clearly worse in opening
    if game_phase == "opening" and eval_swing < -60:
        return True
    
    return False


def detect_pattern_based_error(eval_history: List[Dict[str, Any]], current_eval: Dict[str, Any], player_elo: int, move_number: int) -> bool:
    """
    Advanced error detection based on evaluation patterns over multiple moves.
    Detects:
    1. Gradual deterioration followed by sudden improvement (opponent blundered)
    2. Oscillating evaluations (time pressure errors)
    3. Consistent advantage given away over several moves
    4. Tactical sequence interruption
    
    Args:
        eval_history: List of previous 3 evaluations
        current_eval: Current position evaluation  
        player_elo: Player rating
        move_number: Current move number
        
    Returns:
        True if pattern suggests opponent error
    """
    if len(eval_history) < 3 or not current_eval:
        return False
    
    def extract_cp_value(evaluation: Dict[str, Any]) -> float:
        if not evaluation:
            return 0
        if evaluation.get('type') == 'mate':
            mate_value = evaluation.get('value', 0)
            if mate_value > 0:
                return 2000 - abs(mate_value) * 50
            else:
                return -2000 + abs(mate_value) * 50
        else:
            return float(evaluation.get('value', 0))
    
    # Convert evaluations to centipawn values
    cp_values = [extract_cp_value(eval_dict) for eval_dict in eval_history]
    current_cp = extract_cp_value(current_eval)
    
    # Add current evaluation to the sequence
    cp_sequence = cp_values + [current_cp]
    
    # Pattern 1: Gradual decline followed by sudden recovery (opponent blundered)
    # Example: [100, 50, 20, 150] - opponent was gradually improving their position then blundered
    if len(cp_sequence) == 4:
        trend_before = cp_sequence[2] - cp_sequence[0]  # Overall trend in first 3 moves
        final_jump = cp_sequence[3] - cp_sequence[2]    # Last move change
        
        # If opponent was improving (negative trend for current player) but then gave it back
        if trend_before < -30 and final_jump > 80:  # Gradual loss then sudden gain
            return True
    
    # Pattern 2: Evaluation oscillation (suggests time pressure/calculation errors)
    # Look for large swings back and forth
    swings = [abs(cp_sequence[i] - cp_sequence[i-1]) for i in range(1, len(cp_sequence))]
    if len(swings) >= 2 and all(swing > 60 for swing in swings[-2:]):
        # Two consecutive large evaluation swings suggest erratic play
        return True
    
    # Pattern 3: Consistent advantage erosion followed by stabilization
    # Opponent was steadily losing ground then suddenly stopped the decline
    if len(cp_sequence) == 4:
        declines = [cp_sequence[i-1] - cp_sequence[i] for i in range(1, 3)]  # First two moves
        final_change = cp_sequence[3] - cp_sequence[2]
        
        # If there were consistent declines (opponent improving) then sudden halt
        if all(decline > 20 for decline in declines) and abs(final_change) < 30:
            return True
    
    # Pattern 4: Rating-adjusted thresholds for pattern recognition
    rating_factor = max(0.5, min(2.0, player_elo / 1500))  # Scale 0.5x to 2x based on rating
    
    # Look for any evaluation swing > rating-adjusted threshold
    for i in range(1, len(cp_sequence)):
        swing = abs(cp_sequence[i] - cp_sequence[i-1])
        adjusted_threshold = 100 * rating_factor
        
        if swing > adjusted_threshold:
            return True
    
    return False


def analyze_board(board: chess.Board) -> dict:
    """Runs Stockfish analysis on the given board."""
    try:
        engine_result = run_stockfish_analysis(board.fen())
    except (FileNotFoundError, EngineUnavailableError):
        raise
    except Exception as e:
        raise RuntimeError(f"Stockfish analysis failed: {str(e)}")

    return {
        "fen": board.fen(),
        "analysis": engine_result
    }


def _analyze_all_positions(positions: List[Dict[str, Any]], progress_session_id: Optional[str]) -> List[Dict[str, Any]]:
    """Run one MultiPV-2 engine search per position, in parallel across the engine pool.

    Each position's result serves twice: as the evaluation *after* the move
    that led to it, and (best line + second-best line) as the reference for
    judging the *next* move. Engine-level failures (binary missing, pool
    exhausted) abort the whole analysis; other per-position failures are
    recorded on that position.
    """
    total = len(positions)
    results: List[Optional[Dict[str, Any]]] = [None] * total
    done = 0

    with ThreadPoolExecutor(max_workers=max(1, engine_pool.size)) as executor:
        futures = {
            executor.submit(analyze_position, position["fen"], 2): index
            for index, position in enumerate(positions)
        }
        try:
            for future in as_completed(futures):
                index = futures[future]
                try:
                    results[index] = future.result()
                except (FileNotFoundError, EngineUnavailableError):
                    raise
                except Exception as e:
                    results[index] = {
                        "best_move": None,
                        "evaluation": None,
                        "lines": [],
                        "error": f"Analysis failed: {str(e)}",
                    }
                done += 1
                if progress_session_id:
                    progress_tracker.update_progress(
                        progress_session_id, current=done, total=total, description="Analyzing positions"
                    )
        except BaseException:
            for future in futures:
                future.cancel()
            raise

    return results  # type: ignore[return-value]


DEFAULT_ELO = 1500
MIN_ELO, MAX_ELO = 100, 3500


def _parse_elo(value: Optional[str]) -> Optional[int]:
    """PGN rating header -> int, or None for missing/"?"/non-numeric/out-of-range values."""
    if value is None:
        return None
    value = str(value).strip()
    if not value.isdigit():
        return None
    elo = int(value)
    return elo if MIN_ELO <= elo <= MAX_ELO else None


def resolve_ratings(game_headers: Dict[str, str], override: Optional[int] = None) -> Dict[str, int]:
    """Rating to classify each side's moves with.

    An explicit override (the user typed a rating) applies to both sides.
    Otherwise each side uses its own PGN header (WhiteElo / BlackElo),
    falling back to DEFAULT_ELO when that header is missing or unusable.
    """
    if override is not None:
        return {"white": override, "black": override}
    return {
        "white": _parse_elo(game_headers.get("WhiteElo")) or DEFAULT_ELO,
        "black": _parse_elo(game_headers.get("BlackElo")) or DEFAULT_ELO,
    }


def _book_classification(i: int) -> MoveClassification:
    return MoveClassification(
        label="book",
        delta_ep=0.0,
        color="rgba(128, 128, 128, 0.3)",
        icon="📖",
        description=f"Opening book move (move {i})"
    )


def analyze_pgn_comprehensive(pgn: str, player_elo: int = None, progress_session_id: str = None) -> dict:
    """
    Runs comprehensive analysis on a PGN game.
    Analyzes every position and returns detailed move-by-move analysis with classifications.
    
    Args:
        pgn: PGN string of the game
        player_elo: Rating override applied to both players. If None, each side is
            rated from its own PGN header (WhiteElo / BlackElo), defaulting to 1500.
        progress_session_id: Optional session ID for progress tracking
    """
    try:
        positions = extract_pgn_positions(pgn)
        game = chess.pgn.read_game(io.StringIO(pgn))
        game_headers = dict(game.headers) if game else {}
        ratings = resolve_ratings(game_headers, player_elo)

        try:
            engine_results = _analyze_all_positions(positions, progress_session_id)
        finally:
            if progress_session_id:
                progress_tracker.complete_session(progress_session_id)

        analyzed_positions = []
        evaluation_history = []  # recent evaluations, for opponent-error detection

        for i, position in enumerate(positions):
            engine_result = engine_results[i]
            classification = None

            if i == 0:
                classification = MoveClassification(
                    label="start",
                    delta_ep=0.0,
                    color="rgba(200, 200, 200, 0.2)",
                    icon="🏁",
                    description="Starting position"
                )
            elif position["san_move"]:
                prev_analysis = engine_results[i - 1]
                prev_board = chess.Board(positions[i - 1]["fen"])
                board = chess.Board(position["fen"])
                # Every rating-dependent rule for this move uses the mover's own rating.
                mover_elo = ratings["white"] if prev_board.turn == chess.WHITE else ratings["black"]

                # Detect opponent errors (feeds the mover's "Miss" classification).
                # Uses the mover's rating: Chess.com scales Miss by the rating of the
                # player who failed to capitalize, i.e. the mover.
                opponent_made_error = False
                if evaluation_history and engine_result.get("evaluation"):
                    opponent_made_error = detect_opponent_error(
                        evaluation_history[-1], engine_result.get("evaluation"), mover_elo, i
                    )
                    if not opponent_made_error and len(evaluation_history) >= 3:
                        opponent_made_error = detect_pattern_based_error(
                            evaluation_history[-3:], engine_result.get("evaluation"), mover_elo, i
                        )

                try:
                    move = chess.Move.from_uci(position["uci_move"])
                except Exception:
                    move = None

                prev_lines = prev_analysis.get("lines") or []
                classify_kwargs = dict(
                    eval_before=prev_analysis.get("evaluation"),
                    eval_after=engine_result.get("evaluation"),
                    # The best line's score from the previous position is the
                    # evaluation the best move would have reached.
                    best_eval=prev_analysis.get("evaluation"),
                    best_move_uci=prev_analysis.get("best_move"),
                    second_best_eval=prev_lines[1]["evaluation"] if len(prev_lines) > 1 else None,
                    board_before=prev_board,
                    board_after=board,
                    move=move,
                    player_elo=mover_elo,
                    opponent_made_error=opponent_made_error,
                    move_number=i,
                )

                if move is None:
                    classification = MoveClassification(
                        label="unknown",
                        delta_ep=0.0,
                        color="rgba(128, 128, 128, 0.3)",
                        icon="?",
                        description="Could not analyze move"
                    )
                elif i <= 8:
                    # Opening (first 8 plies): Chess.com-style "book" unless the
                    # move is a real blunder (loses 400+ cp or leaves a 4+ pawn gap).
                    prev_eval = prev_analysis.get("evaluation") or {}
                    curr_eval = engine_result.get("evaluation") or {}
                    if prev_eval and curr_eval:
                        prev_cp = prev_eval.get("value", 0) if prev_eval.get("type") == "cp" else 0
                        curr_cp = curr_eval.get("value", 0) if curr_eval.get("type") == "cp" else 0
                        if prev_board.turn == chess.BLACK:
                            prev_cp, curr_cp = -prev_cp, -curr_cp
                        eval_change = curr_cp - prev_cp
                        if eval_change < -400 or abs(curr_cp) > 400:
                            classification = classify_move(**classify_kwargs)
                        else:
                            classification = _book_classification(i)
                    else:
                        classification = _book_classification(i)
                else:
                    classification = classify_move(**classify_kwargs)

            analyzed_position = {
                **position,
                "analysis": engine_result,
            }
            if classification:
                analyzed_position["classification"] = {
                    "label": classification.label,
                    "delta_ep": classification.delta_ep,
                    "color": classification.color,
                    "icon": classification.icon,
                    "description": classification.description
                }
            analyzed_positions.append(analyzed_position)

            if engine_result.get("evaluation"):
                evaluation_history.append(engine_result.get("evaluation"))
                if len(evaluation_history) > 4:
                    evaluation_history.pop(0)

        classification_stats = {}
        for pos in analyzed_positions:
            label = (pos.get("classification") or {}).get("label")
            if label:
                classification_stats[label] = classification_stats.get(label, 0) + 1

        return {
            "type": "pgn_comprehensive",
            "game_headers": game_headers,
            # Kept as a single number for older frontend code: the override if one
            # was given, otherwise White's rating. `ratings` has both sides.
            "player_elo": player_elo if player_elo is not None else ratings["white"],
            "ratings": ratings,
            "total_positions": len(analyzed_positions),
            "positions": analyzed_positions,
            "moves": [pos["san_move"] for pos in analyzed_positions if pos["san_move"]],  # SAN moves only
            "starting_fen": analyzed_positions[0]["fen"] if analyzed_positions else None,
            "classification_stats": classification_stats
        }
        
    except (FileNotFoundError, EngineUnavailableError):
        raise
    except Exception as e:
        raise RuntimeError(f"Comprehensive PGN analysis failed: {str(e)}")


# --- Main API function ---
def run_analysis(pgn: str = None, fen: str = None, comprehensive: bool = False, player_elo: int = None, progress_session_id: str = None) -> dict:
    """
    Runs analysis on either:
      - A PGN (entire game) - can be comprehensive or final position only
      - A FEN (single position)
    If both are provided, FEN overrides PGN's final position.
    
    Args:
        pgn: PGN string
        fen: FEN string  
        comprehensive: If True and PGN provided, analyze all positions
        player_elo: Player rating for move classification. If None, will try to extract from PGN headers.
        progress_session_id: Optional session ID for progress tracking
    """

    if fen and not pgn:
        # FEN-only analysis
        board = parse_fen(fen)
        return analyze_board(board)

    if pgn:
        if comprehensive:
            # Comprehensive PGN analysis - analyze all positions with classification
            return analyze_pgn_comprehensive(pgn, player_elo, progress_session_id)
        else:
            # Original behavior - analyze final position only
            board = parse_pgn(pgn)
            if fen:
                board = parse_fen(fen)
            return analyze_board(board)

    return {"error": "Either PGN or FEN must be provided."}
