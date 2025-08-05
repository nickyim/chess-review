# backend/analysis/run.py

import chess.pgn
import io
from engine.stockfish_runner import run_stockfish_analysis

def run_analysis(pgn: str, fen: str = None) -> dict:
    """
    Parses the PGN, optionally sets a custom position (FEN),
    and runs analysis using Stockfish or ML models.
    """

    # Step 1: Parse the PGN
    try:
        game = chess.pgn.read_game(io.StringIO(pgn))
        if not game:
            raise ValueError("Invalid PGN format")
    except Exception as e:
        return {"error": f"Failed to parse PGN: {str(e)}"}

    # Step 2: Extract final board state
    board = game.end().board() if game.end() else game.board()
    if fen:
        try:
            board.set_fen(fen)
        except Exception as e:
            return {"error": f"Invalid FEN provided: {str(e)}"}

    # Step 3: Run engine analysis (using your Stockfish wrapper)
    try:
        engine_result = run_stockfish_analysis(board.fen())
    except Exception as e:
        return {"error": f"Stockfish analysis failed: {str(e)}"}

    return {
        "fen": board.fen(),
        "analysis": engine_result
    }
