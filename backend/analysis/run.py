import chess
import chess.pgn
import io
from engine.stockfish_runner import run_stockfish_analysis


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


# --- Analysis helpers ---
def analyze_board(board: chess.Board) -> dict:
    """Runs Stockfish analysis on the given board."""
    try:
        engine_result = run_stockfish_analysis(board.fen())
    except Exception as e:
        raise RuntimeError(f"Stockfish analysis failed: {str(e)}")

    return {
        "fen": board.fen(),
        "analysis": engine_result
    }


# --- Main API function ---
def run_analysis(pgn: str = None, fen: str = None) -> dict:
    """
    Runs analysis on either:
      - A PGN (entire game)
      - A FEN (single position)
    If both are provided, FEN overrides PGN's final position.
    """

    if fen and not pgn:
        # FEN-only analysis
        board = parse_fen(fen)
        return analyze_board(board)

    if pgn:
        # PGN with optional FEN override
        board = parse_pgn(pgn)
        if fen:
            board = parse_fen(fen)
        return analyze_board(board)

    return {"error": "Either PGN or FEN must be provided."}
