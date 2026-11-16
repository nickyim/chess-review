"""Each side's moves are classified with that side's own rating.

No Stockfish needed: engine results are faked and the rating-dependent
functions are patched to record which rating they were called with.
"""

import pytest

from analysis import labelling, run
from analysis.classifier import MoveClassification

# 12 plies so moves past the opening "book" window (ply > 8) reach classify_move.
MOVES = "1. e4 e5 2. Nf3 Nc6 3. Bc4 Bc5 4. c3 Nf6 5. d4 exd4 6. cxd4 Bb4+ *"


def pgn(white_elo=None, black_elo=None):
    headers = ['[Event "Test"]', '[White "w"]', '[Black "b"]']
    if white_elo is not None:
        headers.append(f'[WhiteElo "{white_elo}"]')
    if black_elo is not None:
        headers.append(f'[BlackElo "{black_elo}"]')
    return "\n".join(headers) + "\n\n" + MOVES


def _fake_engine(positions, on_progress=None, should_stop=None):
    return [
        {"best_move": None, "evaluation": {"type": "cp", "value": 20}, "lines": []}
        for _ in positions
    ]


@pytest.fixture
def recorded(monkeypatch):
    """Run the comprehensive analysis with a fake engine; record ratings per ply."""
    calls = {"classify": [], "opponent_error": []}

    def fake_classify(**kwargs):
        mover = "white" if kwargs["board_before"].turn else "black"
        calls["classify"].append((mover, kwargs["player_elo"]))
        return MoveClassification("good", 0.03, "", "", "")

    def fake_opponent_error(eval_before, eval_after, player_elo, move_number):
        calls["opponent_error"].append(player_elo)
        return False

    monkeypatch.setattr(run, "_analyze_all_positions", _fake_engine)
    monkeypatch.setattr(labelling, "classify_move", fake_classify)
    monkeypatch.setattr(labelling, "detect_opponent_error", fake_opponent_error)
    monkeypatch.setattr(labelling, "detect_pattern_based_error", lambda *a, **k: False)
    return calls


def ratings_by_mover(calls):
    seen = {}
    for mover, elo in calls["classify"]:
        seen.setdefault(mover, set()).add(elo)
    return seen


def test_each_side_uses_its_own_pgn_rating(recorded):
    result = run.analyze_pgn_comprehensive(pgn(white_elo=1758, black_elo=1791))
    assert ratings_by_mover(recorded) == {"white": {1758}, "black": {1791}}
    assert result["ratings"] == {"white": 1758, "black": 1791}
    assert result["player_elo"] == 1758  # legacy single-number field


def test_override_applies_to_both_sides(recorded):
    result = run.analyze_pgn_comprehensive(pgn(white_elo=1758, black_elo=1791), player_elo=1200)
    assert ratings_by_mover(recorded) == {"white": {1200}, "black": {1200}}
    assert result["ratings"] == {"white": 1200, "black": 1200}
    assert set(recorded["opponent_error"]) == {1200}


def test_missing_headers_fall_back_to_1500(recorded):
    result = run.analyze_pgn_comprehensive(pgn())
    assert ratings_by_mover(recorded) == {"white": {1500}, "black": {1500}}
    assert result["ratings"] == {"white": 1500, "black": 1500}


def test_one_missing_side_falls_back_independently(recorded):
    run.analyze_pgn_comprehensive(pgn(white_elo="?", black_elo=2105))
    assert ratings_by_mover(recorded) == {"white": {1500}, "black": {2105}}


def test_opponent_error_detection_uses_mover_rating(recorded):
    run.analyze_pgn_comprehensive(pgn(white_elo=1000, black_elo=2400))
    assert set(recorded["opponent_error"]) == {1000, 2400}


@pytest.mark.parametrize("value,expected", [
    ("1791", 1791), (" 1791 ", 1791), ("?", None), ("", None), (None, None),
    ("abc", None), ("-5", None), ("50", None), ("9999", None),
])
def test_parse_elo(value, expected):
    assert run._parse_elo(value) == expected


def test_resolve_ratings_override_wins():
    assert run.resolve_ratings({"WhiteElo": "1758", "BlackElo": "1791"}, 2000) == {
        "white": 2000, "black": 2000,
    }
