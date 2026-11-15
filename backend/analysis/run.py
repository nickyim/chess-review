import chess
import chess.pgn
import io
from tqdm import tqdm
from engine.stockfish_runner import run_stockfish_analysis, EngineUnavailableError
from analysis.classifier import classify_move, MoveClassification
from core.progress import progress_tracker, TQDMProgressCapture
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


def analyze_pgn_comprehensive(pgn: str, player_elo: int = None, progress_session_id: str = None) -> dict:
    """
    Runs comprehensive analysis on a PGN game.
    Analyzes every position and returns detailed move-by-move analysis with classifications.
    
    Args:
        pgn: PGN string of the game
        player_elo: Player rating for move classification. If None, will try to extract from PGN headers.
        progress_session_id: Optional session ID for progress tracking
    """
    try:
        positions = extract_pgn_positions(pgn)
        analyzed_positions = []
        
        # Track evaluation history for sophisticated error detection
        evaluation_history = []
        
        # Add progress bar for comprehensive analysis
        print(f"Starting comprehensive analysis of {len(positions)} positions...")
        
        # Use our custom progress capture if session ID provided
        if progress_session_id:
            progress_bar = TQDMProgressCapture(progress_session_id, positions, desc="Analyzing positions", unit="pos")
        else:
            progress_bar = tqdm(positions, desc="Analyzing positions", unit="pos")
        
        with progress_bar as pbar:
            for i, position in enumerate(pbar):
                try:
                    # Create board from FEN
                    board = chess.Board(position["fen"])
                    
                    # Run Stockfish analysis
                    engine_result = run_stockfish_analysis(position["fen"])
                    
                    # Initialize classification - starting position gets special treatment
                    classification = None
                    
                    # For starting position, don't classify as a "move"
                    if i == 0:
                        classification = MoveClassification(
                            label="start",
                            delta_ep=0.0,
                            color="rgba(200, 200, 200, 0.2)",
                            icon="🏁",
                            description="Starting position"
                        )
                        print(f"Position {i}: Starting position")
                    
                    # Classify the move if this isn't the starting position
                    elif i > 0 and position["san_move"]:
                        # Get previous position data
                        prev_position = positions[i-1]
                        prev_board = chess.Board(prev_position["fen"])
                        
                        # Run analysis on the previous position if we haven't already
                        if i == 1 or not analyzed_positions[-1].get("analysis"):
                            prev_analysis = run_stockfish_analysis(prev_position["fen"])
                        else:
                            prev_analysis = analyzed_positions[-1]["analysis"]
                        
                        # Get the best move analysis from previous position
                        best_move_uci = prev_analysis.get("best_move")
                        best_analysis = None
                        if best_move_uci:
                            # Create a board and apply the best move to get best evaluation
                            best_board = chess.Board(prev_position["fen"])
                            try:
                                best_move = chess.Move.from_uci(best_move_uci)
                                best_board.push(best_move)
                                best_analysis = run_stockfish_analysis(best_board.fen())
                            except:
                                best_analysis = None
                        
                        # Detect opponent errors with sophisticated analysis
                        opponent_made_error = False
                        if len(evaluation_history) >= 1:
                            opponent_made_error = detect_opponent_error(
                                evaluation_history[-1], 
                                engine_result.get("evaluation"), 
                                player_elo,
                                i  # Move number for context
                            )
                            if opponent_made_error:
                                print(f"  → Simple error detected at move {i}")
                            
                            # Enhanced error detection with move pattern analysis
                            if not opponent_made_error and len(evaluation_history) >= 3:
                                pattern_error = detect_pattern_based_error(
                                    evaluation_history[-3:], 
                                    engine_result.get("evaluation"),
                                    player_elo,
                                    i
                                )
                                if pattern_error:
                                    opponent_made_error = True
                                    print(f"  → Pattern-based error detected at move {i}")
                        
                        # Reconstruct the move
                        try:
                            move = chess.Move.from_uci(position["uci_move"])
                        except:
                            move = None
                        
                        # ALWAYS classify the move (even if analysis is missing)
                        if move:
                            # For early game moves (first 12-16 plies), use much more lenient book classification
                            # Chess.com approach: opening moves that don't lose significant material are "book"
                            if i <= 8:  # Extended to first 8 plies to cover more opening theory
                                # If we have evaluation data, check if move is reasonable
                                if prev_analysis and engine_result.get("evaluation"):
                                    prev_cp = prev_analysis.get("evaluation", {}).get("value", 0) if prev_analysis.get("evaluation", {}).get("type") == "cp" else 0
                                    curr_cp = engine_result.get("evaluation", {}).get("value", 0) if engine_result.get("evaluation", {}).get("type") == "cp" else 0
                                    
                                    # Adjust for side to move
                                    if prev_board.turn == chess.BLACK:
                                        prev_cp = -prev_cp
                                        curr_cp = -curr_cp
                                    
                                    eval_change = curr_cp - prev_cp
                                    
                                    # VERY generous thresholds for opening moves
                                    # Only classify as blunder if it's a truly terrible move (losing 400+ cp)
                                    if eval_change < -400 or abs(curr_cp) > 400:
                                        # This is a real blunder (like 1.Qh5, 2.Ke2, etc.)
                                        classification = classify_move(
                                            eval_before=prev_analysis.get("evaluation"),
                                            eval_after=engine_result.get("evaluation"),
                                            best_eval=best_analysis.get("evaluation") if best_analysis else None,
                                            board_before=prev_board,
                                            board_after=board,
                                            move=move,
                                            player_elo=player_elo,
                                            opponent_made_error=opponent_made_error,
                                            move_number=i
                                        )
                                        print(f"Move {i}: {position['san_move']} -> {classification.label} (ΔEP: {classification.delta_ep:.3f}) [opening blunder - eval_change: {eval_change:.0f}cp]")
                                    else:
                                        # Everything else is book in the opening
                                        classification = MoveClassification(
                                            label="book",
                                            delta_ep=0.0,
                                            color="rgba(128, 128, 128, 0.3)",
                                            icon="📖",
                                            description=f"Opening book move (move {i})"
                                        )
                                        print(f"Move {i}: {position['san_move']} -> book (opening move - eval_change: {eval_change:.0f}cp)")
                                else:
                                    # If we don't have evaluation data, default to book for opening
                                    classification = MoveClassification(
                                        label="book",
                                        delta_ep=0.0,
                                        color="rgba(128, 128, 128, 0.3)",
                                        icon="📖",
                                        description=f"Opening book move (move {i})"
                                    )
                                    print(f"Move {i}: {position['san_move']} -> book (opening move, no evaluation)")
                            else:
                                # For moves beyond opening, use normal classification
                                classification = classify_move(
                                    eval_before=prev_analysis.get("evaluation") if prev_analysis else None,
                                    eval_after=engine_result.get("evaluation"),
                                    best_eval=best_analysis.get("evaluation") if best_analysis else None,
                                    board_before=prev_board,
                                    board_after=board,
                                    move=move,
                                    player_elo=player_elo,
                                    opponent_made_error=opponent_made_error,
                                    move_number=i
                                )
                                print(f"Move {i}: {position['san_move']} -> {classification.label} (ΔEP: {classification.delta_ep:.3f})")
                        else:
                            # Fallback classification if move reconstruction fails
                            classification = MoveClassification(
                                label="unknown",
                                delta_ep=0.0,
                                color="rgba(128, 128, 128, 0.3)",
                                icon="?",
                                description="Could not analyze move"
                            )
                            print(f"Move {i}: {position['san_move']} -> unknown (move reconstruction failed)")
                    
                    analyzed_position = {
                        **position,  # Include all position metadata
                        "analysis": engine_result
                    }
                    
                    # Add classification if available
                    if classification:
                        analyzed_position["classification"] = {
                            "label": classification.label,
                            "delta_ep": classification.delta_ep,
                            "color": classification.color,
                            "icon": classification.icon,
                            "description": classification.description
                        }
                    
                    analyzed_positions.append(analyzed_position)
                    
                    # Store current evaluation in history for pattern analysis
                    evaluation_history.append(engine_result.get("evaluation"))
                    
                    # Keep only last 4 evaluations for pattern analysis
                    if len(evaluation_history) > 4:
                        evaluation_history.pop(0)
                    
                except (FileNotFoundError, EngineUnavailableError):
                    # Engine-level failure: every remaining position would fail too,
                    # so abort instead of saving a game full of empty analyses.
                    raise
                except Exception as e:
                    # If analysis fails for one position, still include it without analysis
                    analyzed_position = {
                        **position,
                        "analysis": {
                            "best_move": None,
                            "evaluation": None,
                            "error": f"Analysis failed: {str(e)}"
                        }
                    }
                    analyzed_positions.append(analyzed_position)
        
        # Extract game metadata and try to get player rating from PGN
        game = chess.pgn.read_game(io.StringIO(pgn))
        game_headers = dict(game.headers) if game else {}
        
        # Try to determine player rating from PGN headers if not provided
        if player_elo is None:
            # Try to extract rating from common PGN headers
            white_elo = game_headers.get('WhiteElo')
            black_elo = game_headers.get('BlackElo')
            
            # Use the first available rating, or default to 1500
            if white_elo and white_elo.isdigit():
                player_elo = int(white_elo)
            elif black_elo and black_elo.isdigit():
                player_elo = int(black_elo)
            else:
                player_elo = 1500  # Default fallback
        
        # Calculate classification statistics
        classifications = [pos.get("classification") for pos in analyzed_positions if pos.get("classification")]
        classification_stats = {}
        for classification in classifications:
            if classification:
                label = classification["label"]
                classification_stats[label] = classification_stats.get(label, 0) + 1
        
        return {
            "type": "pgn_comprehensive",
            "game_headers": game_headers,
            "player_elo": player_elo,  # Include the actual rating used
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
