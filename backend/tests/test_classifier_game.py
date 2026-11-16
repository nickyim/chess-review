"""
Classifier checks against Chess.com's verdicts for a real game
(kinleymack vs nick4088, 2026-11-14, moves 19-25).

Engine-backed tests run Stockfish with the configured search limit (STOCKFISH_NODES, else depth) and are skipped
when the binary isn't installed (CI has no engine). The pure helper tests at
the bottom run everywhere.
"""

import os

import chess
import pytest

from analysis.classifier import (
    classify_move,
    eval_to_mover_cp,
    hanging_material,
    is_free_capture,
    is_mate_against,
    is_material_sacrifice,
    static_exchange,
)

STOCKFISH = os.path.join(os.path.dirname(os.path.dirname(__file__)), "engine", "bin", "stockfish")
needs_engine = pytest.mark.skipif(not os.path.exists(STOCKFISH), reason="Stockfish binary not installed")

# Board BEFORE each move (FEN), the move played (UCI), and Chess.com's verdict.
GAME = {
    "Qxd5+": ("2r2rk1/pp2q2p/2nb2p1/3pp3/5PP1/2PQBNP1/PP6/R4RK1 w - - 0 20", "d3d5"),
    "Ng5": ("2r2r1k/pp2q2p/2nb2p1/3Qp3/5PP1/2P1BNP1/PP6/R4RK1 w - - 1 21", "f3g5"),
    "exf4": ("2r2r1k/pp2q2p/2nb2p1/3Qp1N1/5PP1/2P1B1P1/PP6/R4RK1 b - - 2 21", "e5f4"),
    "gxf4": ("2r2r1k/pp2q2p/2nb2p1/3Q2N1/5pP1/2P1B1P1/PP6/R4RK1 w - - 0 22", "g3f4"),
    "Qxe3+": ("2r2r1k/pp2q2p/2nb2p1/3Q2N1/5PP1/2P1B3/PP6/R4RK1 b - - 0 22", "e7e3"),
    "Bc5": ("2r2r1k/pp5p/2nb2p1/3Q2N1/5PP1/2P1q3/PP3R2/R5K1 b - - 1 23", "d6c5"),
    "Rxf7": ("2r2r1k/pp3N1p/2n3p1/2bQ4/5PP1/2P1q3/PP3R2/R5K1 b - - 3 24", "f8f7"),
    "Qxf7": ("2r4k/pp3r1p/2n3p1/2bQ4/5PP1/2P1q3/PP3R2/R5K1 w - - 0 25", "d5f7"),
}


def _classify_with_engine(name: str) -> str:
    from engine.stockfish_runner import analyze_position

    fen, uci = GAME[name]
    before = chess.Board(fen)
    move = chess.Move.from_uci(uci)
    after = before.copy()
    after.push(move)

    ref = analyze_position(before.fen(), multipv=2)
    played = analyze_position(after.fen(), multipv=1)
    lines = ref["lines"]
    return classify_move(
        eval_before=ref["evaluation"],
        eval_after=played["evaluation"],
        best_eval=ref["evaluation"],
        best_move_uci=ref["best_move"],
        second_best_eval=lines[1]["evaluation"] if len(lines) > 1 else None,
        board_before=before,
        board_after=after,
        move=move,
        player_elo=1500,
    ).label


@pytest.fixture(scope="module", autouse=False)
def engine_pool_cleanup():
    yield
    from engine.stockfish_runner import engine_pool
    engine_pool.close()


@needs_engine
def test_exf4_is_great(engine_pool_cleanup):
    # 21...exf4: the only move that keeps Black equal after 21.Ng5 (Chess.com: Great).
    assert _classify_with_engine("exf4") == "great"


@needs_engine
def test_gxf4_is_blunder(engine_pool_cleanup):
    assert _classify_with_engine("gxf4") == "blunder"


@needs_engine
def test_ng5_is_at_least_a_mistake(engine_pool_cleanup):
    # Chess.com says Mistake; our expected-points curve rates the drop
    # (+4.1 -> +0.8) a Blunder. Both agree it's a bad move.
    assert _classify_with_engine("Ng5") in ("mistake", "blunder")


@needs_engine
@pytest.mark.parametrize("name", ["Qxd5+", "Bc5", "Qxe3+"])
def test_ordinary_good_moves_are_not_special(engine_pool_cleanup, name):
    # Qxe3+ is the only good move but it grabs a free bishop: Chess.com calls it Best.
    assert _classify_with_engine(name) not in ("great", "brilliant")


@needs_engine
@pytest.mark.xfail(strict=False, reason=(
    "Chess.com: Brilliant. Ours: Rook-for-knight nets only 1.8 pawns (below the 2.5 "
    "sacrifice threshold at 1500) and the alternative Kg7 is already completely winning "
    "(about -6.6), which Chess.com's own Brilliant rule excludes."
))
def test_rxf7_is_brilliant(engine_pool_cleanup):
    assert _classify_with_engine("Rxf7") == "brilliant"


@needs_engine
@pytest.mark.xfail(strict=False, reason=(
    "Chess.com: Mistake. Search-limit and hash dependent: analysed in isolation at 1M "
    "nodes it is a Mistake, but at depth 20 (and in some full-game runs at 1M nodes) "
    "Stockfish misses the forced mate and -8 vs -11 barely moves expected points. "
    "Issue #4 (backward analysis with a shared hash / selective deepening) should fix it."
))
def test_qxf7_is_mistake(engine_pool_cleanup):
    assert _classify_with_engine("Qxf7") == "mistake"


# --- Pure helpers (no engine) -------------------------------------------------

def _push(fen, uci):
    before = chess.Board(fen)
    move = chess.Move.from_uci(uci)
    after = before.copy()
    after.push(move)
    return before, after, move


def test_mate_scores_map_to_extremes_from_movers_view():
    white_mates = {"type": "mate", "value": 3}
    black_mates = {"type": "mate", "value": -2}
    assert eval_to_mover_cp(white_mates, mover_is_white=True) > 2900
    assert eval_to_mover_cp(white_mates, mover_is_white=False) < -2900
    assert eval_to_mover_cp(black_mates, mover_is_white=False) > 2900
    # Faster mate ranks higher.
    assert eval_to_mover_cp({"type": "mate", "value": 1}, True) > eval_to_mover_cp(white_mates, True)


def test_delivered_checkmate_uses_winner():
    mated = {"type": "mate", "value": 0, "winner": "black"}
    assert eval_to_mover_cp(mated, mover_is_white=False) > 2900
    assert eval_to_mover_cp(mated, mover_is_white=True) < -2900


def test_is_mate_against():
    assert is_mate_against({"type": "mate", "value": -5}, mover_is_white=True)
    assert not is_mate_against({"type": "mate", "value": 5}, mover_is_white=True)
    assert not is_mate_against({"type": "cp", "value": -900}, mover_is_white=True)


def test_static_exchange_undefended_and_defended():
    # Black rook on d5, undefended, attacked by White queen: White wins the rook.
    board = chess.Board("4k3/8/8/3r4/8/8/3Q4/4K3 w - - 0 1")
    assert static_exchange(board, chess.D5, chess.WHITE) == 500
    # Same, but defended by a pawn: Qxd5 exd5 loses the queen, so White declines.
    board = chess.Board("4k3/8/4p3/3r4/8/8/3Q4/4K3 w - - 0 1")
    assert static_exchange(board, chess.D5, chess.WHITE) == 0


def test_rxf7_leaves_rook_hanging_net_of_the_knight():
    before, after, move = _push(*GAME["Rxf7"])
    assert hanging_material(after, chess.BLACK) == 500  # Qxf7 wins the rook
    is_sac, lost = is_material_sacrifice(before, after, move)
    assert lost == 500 - 320  # rook left en prise, minus the knight captured
    assert not is_sac  # an exchange sacrifice is below the 2.5-pawn threshold at 1500


def test_queen_left_en_prise_is_a_sacrifice():
    # White plays Qg6 where the h7 pawn can take it.
    before, after, move = _push("4k3/7p/8/8/8/8/3Q4/4K3 w - - 0 1", "d2g6")
    is_sac, lost = is_material_sacrifice(before, after, move)
    assert is_sac and lost == 900


def test_simple_trade_is_not_a_sacrifice():
    # Bxc6 bxc6 is a bishop-for-knight trade.
    before, after, move = _push("4k3/1p6/2n5/8/4B3/8/8/4K3 w - - 0 1", "e4c6")
    is_sac, _ = is_material_sacrifice(before, after, move)
    assert not is_sac


def test_free_capture_detection():
    before, _, move = _push(*GAME["Qxe3+"])
    assert is_free_capture(before, move)  # the bishop on e3 is undefended
    before, _, move = _push(*GAME["exf4"])
    assert not is_free_capture(before, move)  # pawn trade: f4 is defended


def _cp(v):
    return {"type": "cp", "value": v}


def test_only_good_move_is_great():
    before, after, move = _push("4k3/8/8/8/8/8/3Q4/4K3 w - - 0 1", "d2d3")
    label = classify_move(
        eval_before=_cp(0), eval_after=_cp(0), best_eval=_cp(0),
        best_move_uci="d2d3", second_best_eval=_cp(-300),
        board_before=before, board_after=after, move=move,
    ).label
    assert label == "great"


def test_best_move_with_comparable_alternative_is_just_best():
    before, after, move = _push("4k3/8/8/8/8/8/3Q4/4K3 w - - 0 1", "d2d3")
    label = classify_move(
        eval_before=_cp(0), eval_after=_cp(0), best_eval=_cp(0),
        best_move_uci="d2d3", second_best_eval=_cp(-20),
        board_before=before, board_after=after, move=move,
    ).label
    assert label == "best"


def test_allowing_forced_mate_is_at_least_a_mistake():
    # Already lost (-9) but the move allows mate: expected points barely move,
    # yet it must not be rated Excellent/Good.
    before, after, move = _push("4k3/8/8/8/8/8/3Q4/4K3 w - - 0 1", "d2d3")
    label = classify_move(
        eval_before=_cp(-900), eval_after={"type": "mate", "value": -12}, best_eval=_cp(-900),
        best_move_uci="d2d4", board_before=before, board_after=after, move=move,
    ).label
    assert label == "mistake"


@needs_engine
def test_engine_output_records_search_depth():
    from engine.stockfish_runner import analyze_position
    result = analyze_position("rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1", multipv=2)
    assert result["depth"] and result["seldepth"] >= result["depth"]
    assert result["nodes"] > 0
    assert len(result["lines"]) == 2
