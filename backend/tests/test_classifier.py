import chess
import pytest

from analysis.classifier import (
    classify_move,
    cp_to_ep,
    get_material_balance,
    get_position_status,
    is_material_sacrifice,
)


def cp(value):
    return {"type": "cp", "value": value}


def test_cp_to_ep_is_half_at_zero():
    assert cp_to_ep(0) == pytest.approx(0.5)


def test_cp_to_ep_is_monotonic():
    values = [cp_to_ep(x) for x in range(-1000, 1001, 100)]
    assert values == sorted(values)


def test_cp_to_ep_is_symmetric():
    for x in (50, 200, 800):
        assert cp_to_ep(x) + cp_to_ep(-x) == pytest.approx(1.0)


def test_higher_rated_players_need_bigger_swings():
    assert cp_to_ep(200, elo=800) > cp_to_ep(200, elo=2500)


def test_material_balance_start_and_after_capture():
    board = chess.Board()
    assert get_material_balance(board) == 0
    board = chess.Board("rnb1kbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1")  # black lacks queen
    assert get_material_balance(board) == 900


def _sacrifice(fen, uci):
    before = chess.Board(fen)
    move = chess.Move.from_uci(uci)
    after = before.copy(); after.push(move)
    return is_material_sacrifice(before, after, move)


def test_winning_a_pawn_is_not_a_sacrifice():
    assert _sacrifice("4k3/8/8/3p4/8/8/3Q4/4K3 w - - 0 1", "d2d5") == (False, 0)


def test_quiet_move_is_not_a_sacrifice():
    assert _sacrifice("4k3/8/2p5/8/8/8/3Q4/4K3 w - - 0 1", "d2d1") == (False, 0)


def test_sacrifice_detected_when_board_after_includes_recapture():
    # White Qxd5 and black recaptures cxd5 (board_after is the position after the recapture):
    # white is down a queen for a pawn => 800cp lost, well over the threshold.
    before = chess.Board("4k3/8/2p1p3/3p4/8/8/3Q4/4K3 w - - 0 1")
    after = chess.Board("4k3/8/4p3/3p4/8/8/8/4K3 b - - 0 2")
    is_sac, lost = is_material_sacrifice(before, after, chess.Move.from_uci("d2d5"))
    assert is_sac is True
    assert lost == 800


def test_position_status_thresholds():
    assert get_position_status(0.5) == "equal"
    assert get_position_status(0.9) == "winning"
    assert get_position_status(0.1) == "losing"


def _classify(fen, uci, before, after, best, **kw):
    board_before = chess.Board(fen)
    move = chess.Move.from_uci(uci)
    board_after = board_before.copy(); board_after.push(move)
    return classify_move(before, after, best, board_before, board_after, move, **kw)


ITALIAN = "r1bqkbnr/pppp1ppp/2n5/4p3/4P3/5N2/PPPP1PPP/RNBQKB1R w KQkq - 2 3"


def test_blunder_is_classified_as_blunder():
    # White drops from roughly equal to clearly worse (eval from white's POV)
    result = _classify(ITALIAN, "f3g5", cp(30), cp(-450), cp(30), move_number=3)
    assert result.label == "blunder"
    assert result.delta_ep > 0.2  # delta_ep is the expected-points loss, as a positive number


def test_playing_best_move_is_not_a_mistake():
    result = _classify(ITALIAN, "f1c4", cp(30), cp(30), cp(30), move_number=3)
    assert result.label not in {"blunder", "mistake", "inaccuracy", "miss"}
