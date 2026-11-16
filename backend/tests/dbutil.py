"""Helpers for tests that need the real (test) Postgres database."""

import chess
import pytest
from sqlalchemy import text

from db.database import engine


def require_db():
    """Skip the calling test module if the test DB is unreachable or not migrated."""
    try:
        with engine.connect() as conn:
            conn.execute(text("select 1 from analysis_jobs limit 1"))
    except Exception as exc:
        pytest.skip(f"test database unavailable: {exc.__class__.__name__}", allow_module_level=True)


def truncate_all():
    with engine.begin() as conn:
        conn.execute(text(
            "truncate users, games, analyses, analysis_jobs, rate_limit_events, device_sessions, "
            "refresh_token_families, auth_identities restart identity cascade"
        ))


def make_user(email: str) -> int:
    with engine.begin() as conn:
        return conn.execute(
            text("insert into users (email, name, roles) values (:e, :e, '[]') returning id"), {"e": email}
        ).scalar_one()


def make_game(user_id: int, pgn: str = "1. e4 e5 *") -> int:
    with engine.begin() as conn:
        return conn.execute(
            text("insert into games (user_id, pgn) values (:u, :p) returning id"), {"u": user_id, "p": pgn}
        ).scalar_one()


SHORT_GAME = (
    '[Event "Test"]\n[White "w"]\n[Black "b"]\n[WhiteElo "1700"]\n[BlackElo "1650"]\n\n'
    "1. e4 e5 2. Nf3 Nc6 3. Bc4 Bc5 4. c3 Nf6 5. d4 exd4 6. cxd4 Bb4+ 7. Nc3 Nxe4 *"
)


def fake_engine_data(pgn: str = SHORT_GAME):
    """Deterministic, engine-free engine data in the stored format.

    Each position's best move is the move actually played next (when there is
    one) and a second line is another legal move scored 150 cp worse for the
    side to move, so classification has everything it needs.
    """
    from analysis.labelling import ENGINE_DATA_FORMAT
    from analysis.run import extract_pgn_positions
    import chess.pgn
    import io

    positions = extract_pgn_positions(pgn)
    headers = dict(chess.pgn.read_game(io.StringIO(pgn)).headers)
    out = []
    for i, pos in enumerate(positions):
        board = chess.Board(pos["fen"])
        sign = 1 if board.turn == chess.WHITE else -1
        cp = 30 if i % 3 else -40  # small swings so some moves aren't "best"
        next_move = positions[i + 1]["uci_move"] if i + 1 < len(positions) else None
        legal = [m.uci() for m in board.legal_moves]
        best = next_move if (next_move and i % 4) else legal[0]
        second = next(m for m in legal if m != best)
        out.append({**pos, "engine": {
            "best_move": best,
            "evaluation": {"type": "cp", "value": cp},
            "lines": [
                {"move": best, "evaluation": {"type": "cp", "value": cp}},
                {"move": second, "evaluation": {"type": "cp", "value": cp - 150 * sign}},
            ],
        }})
    return {"format": ENGINE_DATA_FORMAT, "game_headers": headers,
            "engine": {"limit": {"nodes": 1}, "multipv": 2}, "positions": out}
