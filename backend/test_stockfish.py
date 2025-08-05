# backend/engine/test_stockfish.py

from stockfish import Stockfish
import os

# Path relative to this script
stockfish_path = os.path.join("engine", "bin", "stockfish")

if not os.path.isfile(stockfish_path):
    print(f"❌ Binary not found at {stockfish_path}")
    exit(1)

try:
    sf = Stockfish(path=stockfish_path)

    # Test by setting a FEN and getting best move
    fen = "r1bqkbnr/pppppppp/n7/8/8/5N2/PPPPPPPP/RNBQKB1R w KQkq - 2 2"
    sf.set_fen_position(fen)

    best_move = sf.get_best_move()
    evaluation = sf.get_evaluation()

    print("✅ Stockfish is running!")
    print("Best move:", best_move)
    print("Evaluation:", evaluation)

except Exception as e:
    print(f"❌ Error initializing or using Stockfish: {e}")
