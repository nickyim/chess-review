import chess
import chess.pgn
import io
from engine.stockfish_runner import run_stockfish_analysis
from typing import List, Dict, Any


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


def analyze_pgn_comprehensive(pgn: str) -> dict:
    """
    Runs comprehensive analysis on a PGN game.
    Analyzes every position and returns detailed move-by-move analysis.
    """
    try:
        positions = extract_pgn_positions(pgn)
        analyzed_positions = []
        
        for i, position in enumerate(positions):
            try:
                # Create board from FEN
                board = chess.Board(position["fen"])
                
                # Run Stockfish analysis
                engine_result = run_stockfish_analysis(position["fen"])
                
                analyzed_position = {
                    **position,  # Include all position metadata
                    "analysis": engine_result
                }
                
                analyzed_positions.append(analyzed_position)
                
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
        
        # Extract game metadata
        game = chess.pgn.read_game(io.StringIO(pgn))
        game_headers = dict(game.headers) if game else {}
        
        return {
            "type": "pgn_comprehensive",
            "game_headers": game_headers,
            "total_positions": len(analyzed_positions),
            "positions": analyzed_positions,
            "moves": [pos["san_move"] for pos in analyzed_positions if pos["san_move"]],  # SAN moves only
            "starting_fen": analyzed_positions[0]["fen"] if analyzed_positions else None
        }
        
    except Exception as e:
        raise RuntimeError(f"Comprehensive PGN analysis failed: {str(e)}")


# --- Main API function ---
def run_analysis(pgn: str = None, fen: str = None, comprehensive: bool = False) -> dict:
    """
    Runs analysis on either:
      - A PGN (entire game) - can be comprehensive or final position only
      - A FEN (single position)
    If both are provided, FEN overrides PGN's final position.
    
    Args:
        pgn: PGN string
        fen: FEN string  
        comprehensive: If True and PGN provided, analyze all positions
    """

    if fen and not pgn:
        # FEN-only analysis
        board = parse_fen(fen)
        return analyze_board(board)

    if pgn:
        if comprehensive:
            # Comprehensive PGN analysis - analyze all positions
            return analyze_pgn_comprehensive(pgn)
        else:
            # Original behavior - analyze final position only
            board = parse_pgn(pgn)
            if fen:
                board = parse_fen(fen)
            return analyze_board(board)

    return {"error": "Either PGN or FEN must be provided."}
