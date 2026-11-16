import chess
import chess.pgn
import io
from concurrent.futures import ThreadPoolExecutor, as_completed
from engine.stockfish_runner import (
    run_stockfish_analysis, analyze_position, engine_pool, engine_limit_description, EngineUnavailableError,
)
from analysis.labelling import (  # noqa: F401  (re-exported for older imports)
    ENGINE_DATA_FORMAT, classify_game, resolve_ratings, _parse_elo,
    detect_opponent_error, detect_pattern_based_error,
)
from typing import Callable, List, Dict, Any, Optional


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


def validate_pgn(pgn: str) -> None:
    """Raise ValueError unless the PGN parses cleanly and has at least one move.
    (python-chess logs illegal moves and stops instead of raising.)"""
    game = chess.pgn.read_game(io.StringIO(pgn))
    if game is None:
        raise ValueError("Invalid PGN format")
    if game.errors:
        raise ValueError(f"Invalid PGN: {game.errors[0]}")
    if game.next() is None:
        raise ValueError("PGN contains no moves")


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


class AnalysisCancelled(Exception):
    """Raised when should_stop() asks an in-progress analysis to stop."""


def _analyze_all_positions(
    positions: List[Dict[str, Any]],
    on_progress: Optional[Callable[[int, int], None]] = None,
    should_stop: Optional[Callable[[], bool]] = None,
) -> List[Dict[str, Any]]:
    """Run one MultiPV-2 engine search per position, in parallel across the engine pool.

    Each position's result serves twice: as the evaluation *after* the move
    that led to it, and (best line + second-best line) as the reference for
    judging the *next* move. Engine-level failures (binary missing, pool
    exhausted) abort the whole analysis; other per-position failures are
    recorded on that position. `should_stop` is polled after every position;
    returning True cancels the remaining searches (AnalysisCancelled).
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
                if on_progress:
                    on_progress(done, total)
                if should_stop and should_stop():
                    raise AnalysisCancelled()
        except BaseException:
            for future in futures:
                future.cancel()
            raise

    return results  # type: ignore[return-value]


def compute_engine_data(
    pgn: str,
    on_progress: Optional[Callable[[int, int], None]] = None,
    should_stop: Optional[Callable[[], bool]] = None,
) -> Dict[str, Any]:
    """Engine phase: run Stockfish on every position of a game.

    Returns raw engine output only (no labels), in the format documented in
    analysis/labelling.py. This is what workers store in analyses.engine_data.
    """
    positions = extract_pgn_positions(pgn)
    game = chess.pgn.read_game(io.StringIO(pgn))
    game_headers = dict(game.headers) if game else {}
    engine_results = _analyze_all_positions(positions, on_progress, should_stop)
    return {
        "format": ENGINE_DATA_FORMAT,
        "game_headers": game_headers,
        "engine": {"limit": engine_limit_description(), "multipv": 2},
        "positions": [
            {**position, "engine": engine_results[i]} for i, position in enumerate(positions)
        ],
    }


def analyze_pgn_comprehensive(
    pgn: str,
    player_elo: Optional[int] = None,
    on_progress: Optional[Callable[[int, int], None]] = None,
) -> dict:
    """Engine phase + labelling in one call (used by tests and scripts; the
    API goes through the job queue instead).

    player_elo: rating override applied to both players. If None, each side is
    rated from its own PGN header (WhiteElo / BlackElo), defaulting to 1500.
    """
    try:
        engine_data = compute_engine_data(pgn, on_progress=on_progress)
        return classify_game(engine_data, player_elo)
    except (FileNotFoundError, EngineUnavailableError):
        raise
    except Exception as e:
        raise RuntimeError(f"Comprehensive PGN analysis failed: {str(e)}")


# --- Main API function ---
def run_analysis(pgn: str = None, fen: str = None, comprehensive: bool = False, player_elo: int = None) -> dict:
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
    """

    if fen and not pgn:
        # FEN-only analysis
        board = parse_fen(fen)
        return analyze_board(board)

    if pgn:
        if comprehensive:
            # Comprehensive PGN analysis - analyze all positions with classification
            return analyze_pgn_comprehensive(pgn, player_elo)
        else:
            # Original behavior - analyze final position only
            board = parse_pgn(pgn)
            if fen:
                board = parse_fen(fen)
            return analyze_board(board)

    return {"error": "Either PGN or FEN must be provided."}
