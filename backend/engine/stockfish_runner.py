# backend/engine/stockfish_runner.py

from stockfish import Stockfish
import os

# Dynamically resolve binary path
STOCKFISH_PATH = os.path.join(os.path.dirname(__file__), "bin", "stockfish")

def run_stockfish_analysis(fen: str):
    if not os.path.exists(STOCKFISH_PATH):
        raise FileNotFoundError(f"Stockfish binary not found at {STOCKFISH_PATH}")

    try:
        stockfish = Stockfish(path=STOCKFISH_PATH)
        stockfish.set_fen_position(fen)

        best_move = stockfish.get_best_move()
        evaluation = stockfish.get_evaluation()

        return {
            "best_move": best_move,
            "evaluation": evaluation
        }
    except Exception as e:
        raise RuntimeError(f"Failed to run analysis: {e}")
