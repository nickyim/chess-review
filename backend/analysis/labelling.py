"""
Labelling: stored engine output + ratings -> move classifications.

Pure functions only: nothing here runs Stockfish or touches the database.
That is what lets saved games be re-labelled in milliseconds when the rules
change (see CLASSIFIER_VERSION), and what the /api/classify endpoint and
future browser/mobile engines plug into.

Engine data format (produced by analysis.run.compute_engine_data and stored
in analyses.engine_data):

    {
      "format": 1,
      "game_headers": {...PGN headers...},
      "engine": {"limit": {"nodes": N} | {"depth": D}, "multipv": 2},
      "positions": [
        {"ply", "move_number", "side_to_move", "fen", "san_move", "uci_move",
         "engine": {"best_move", "evaluation", "lines": [{"move", "evaluation"}], "error"?}},
        ...
      ]
    }

Evaluations are White-POV dicts: {"type": "cp"|"mate", "value": int}.
"""

from typing import Any, Dict, List, Optional

import chess

from analysis.classifier import MoveClassification, classify_move

# Bump whenever labelling *behaviour* changes (thresholds, EP curve, rules in
# classifier.py or here). Saved analyses with an older version are re-labelled
# from their stored engine data the next time they're opened.
# tests/test_classifier_version.py fails if the labelling code changes without a bump.
CLASSIFIER_VERSION = 1

ENGINE_DATA_FORMAT = 1

DEFAULT_ELO = 1500
MIN_ELO, MAX_ELO = 100, 3500


# --- Ratings ---------------------------------------------------------------

def _parse_elo(value: Optional[str]) -> Optional[int]:
    """PGN rating header -> int, or None for missing/"?"/non-numeric/out-of-range values."""
    if value is None:
        return None
    value = str(value).strip()
    if not value.isdigit():
        return None
    elo = int(value)
    return elo if MIN_ELO <= elo <= MAX_ELO else None


def resolve_ratings(game_headers: Dict[str, str], override: Optional[int] = None) -> Dict[str, int]:
    """Rating to classify each side's moves with.

    An explicit override (the user typed a rating) applies to both sides.
    Otherwise each side uses its own PGN header (WhiteElo / BlackElo),
    falling back to DEFAULT_ELO when that header is missing or unusable.
    """
    if override is not None:
        return {"white": override, "black": override}
    return {
        "white": _parse_elo(game_headers.get("WhiteElo")) or DEFAULT_ELO,
        "black": _parse_elo(game_headers.get("BlackElo")) or DEFAULT_ELO,
    }


# --- Opponent-error detection (feeds "Miss") -------------------------------

def _cp_value(evaluation: Optional[Dict[str, Any]]) -> float:
    if not evaluation:
        return 0
    if evaluation.get('type') == 'mate':
        mate_value = evaluation.get('value', 0)
        if mate_value > 0:
            return 2000 - abs(mate_value) * 50
        return -2000 + abs(mate_value) * 50
    return float(evaluation.get('value', 0))


def detect_opponent_error(eval_before: Dict[str, Any], eval_after: Dict[str, Any], player_elo: int, move_number: int) -> bool:
    """Did the opponent's last move hand over a significant advantage?

    Combines the size of the evaluation swing, the player's rating (stronger
    players need bigger swings), the game phase, and mate transitions.
    """
    cp_before = _cp_value(eval_before)
    cp_after = _cp_value(eval_after)
    eval_swing = cp_after - cp_before

    if move_number <= 12:
        game_phase = "opening"
    elif move_number <= 30:
        game_phase = "middlegame"
    else:
        game_phase = "endgame"

    if player_elo >= 2200:
        base_threshold = 150
    elif player_elo >= 1800:
        base_threshold = 120
    elif player_elo >= 1400:
        base_threshold = 100
    else:
        base_threshold = 80

    phase_multiplier = {"opening": 0.8, "middlegame": 1.0, "endgame": 1.2}
    threshold = base_threshold * phase_multiplier[game_phase]

    mate_before = eval_before.get('type') == 'mate'
    mate_after = eval_after.get('type') == 'mate'
    if mate_before != mate_after:
        if mate_before and not mate_after:
            return True  # lost a forced mate
        return eval_swing < -threshold * 0.5  # allowed a forced mate

    if abs(eval_swing) >= threshold:
        return True
    if abs(eval_swing) >= 300:  # 3+ pawns is almost always tactical
        return True
    if game_phase == "endgame" and abs(eval_swing) >= 80:
        return True
    if game_phase == "opening" and eval_swing < -60:
        return True
    return False


def detect_pattern_based_error(eval_history: List[Dict[str, Any]], current_eval: Dict[str, Any], player_elo: int, move_number: int) -> bool:
    """Opponent-error detection from the last few evaluations (oscillation,
    gradual decline then sudden swing, etc.)."""
    if len(eval_history) < 3 or not current_eval:
        return False

    cp_sequence = [_cp_value(e) for e in eval_history] + [_cp_value(current_eval)]

    if len(cp_sequence) == 4:
        trend_before = cp_sequence[2] - cp_sequence[0]
        final_jump = cp_sequence[3] - cp_sequence[2]
        if trend_before < -30 and final_jump > 80:
            return True

    swings = [abs(cp_sequence[i] - cp_sequence[i - 1]) for i in range(1, len(cp_sequence))]
    if len(swings) >= 2 and all(swing > 60 for swing in swings[-2:]):
        return True

    if len(cp_sequence) == 4:
        declines = [cp_sequence[i - 1] - cp_sequence[i] for i in range(1, 3)]
        final_change = cp_sequence[3] - cp_sequence[2]
        if all(decline > 20 for decline in declines) and abs(final_change) < 30:
            return True

    rating_factor = max(0.5, min(2.0, player_elo / 1500))
    for i in range(1, len(cp_sequence)):
        if abs(cp_sequence[i] - cp_sequence[i - 1]) > 100 * rating_factor:
            return True
    return False


# --- Single move -----------------------------------------------------------

def classification_to_dict(c: MoveClassification) -> Dict[str, Any]:
    return {
        "label": c.label,
        "delta_ep": c.delta_ep,
        "color": c.color,
        "icon": c.icon,
        "description": c.description,
    }


def classify_single_move(
    fen_before: str,
    uci_move: str,
    engine_before: Dict[str, Any],
    engine_after: Dict[str, Any],
    player_elo: int = DEFAULT_ELO,
    opponent_made_error: bool = False,
    move_number: Optional[int] = None,
) -> MoveClassification:
    """Label one move from engine output for the positions before and after it.

    engine_before needs "evaluation", "best_move" and ideally "lines" (MultiPV 2);
    engine_after needs "evaluation". Raises ValueError for an illegal move.
    """
    board_before = chess.Board(fen_before)
    move = chess.Move.from_uci(uci_move)
    if move not in board_before.legal_moves:
        raise ValueError(f"Illegal move {uci_move} in {fen_before}")
    board_after = board_before.copy()
    board_after.push(move)

    lines = engine_before.get("lines") or []
    return classify_move(
        eval_before=engine_before.get("evaluation"),
        eval_after=engine_after.get("evaluation"),
        # The best line's score from the previous position is the evaluation
        # the best move would have reached.
        best_eval=engine_before.get("evaluation"),
        best_move_uci=engine_before.get("best_move"),
        second_best_eval=lines[1]["evaluation"] if len(lines) > 1 else None,
        board_before=board_before,
        board_after=board_after,
        move=move,
        player_elo=player_elo,
        opponent_made_error=opponent_made_error,
        move_number=move_number if move_number is not None else board_before.fullmove_number,
    )


# --- Whole game ------------------------------------------------------------

def _start_classification() -> MoveClassification:
    return MoveClassification(
        label="start", delta_ep=0.0, color="rgba(200, 200, 200, 0.2)",
        icon="🏁", description="Starting position",
    )


def _book_classification(i: int) -> MoveClassification:
    return MoveClassification(
        label="book", delta_ep=0.0, color="rgba(128, 128, 128, 0.3)",
        icon="📖", description=f"Opening book move (move {i})",
    )


def _unknown_classification() -> MoveClassification:
    return MoveClassification(
        label="unknown", delta_ep=0.0, color="rgba(128, 128, 128, 0.3)",
        icon="?", description="Could not analyze move",
    )


def _is_book(i: int, prev_engine: Dict[str, Any], engine: Dict[str, Any], mover_is_white: bool) -> bool:
    """First 8 plies are "book" unless the move is a real blunder
    (loses 400+ cp or leaves a 4+ pawn gap)."""
    if i > 8:
        return False
    prev_eval = prev_engine.get("evaluation") or {}
    curr_eval = engine.get("evaluation") or {}
    if not (prev_eval and curr_eval):
        return True
    prev_cp = prev_eval.get("value", 0) if prev_eval.get("type") == "cp" else 0
    curr_cp = curr_eval.get("value", 0) if curr_eval.get("type") == "cp" else 0
    if not mover_is_white:
        prev_cp, curr_cp = -prev_cp, -curr_cp
    return not (curr_cp - prev_cp < -400 or abs(curr_cp) > 400)


def classify_game(engine_data: Dict[str, Any], rating_override: Optional[int] = None) -> Dict[str, Any]:
    """Build the full rendered analysis (positions + engine results + labels)
    from stored engine data. Deterministic: same input -> same output."""
    positions = engine_data["positions"]
    game_headers = engine_data.get("game_headers") or {}
    ratings = resolve_ratings(game_headers, rating_override)

    analyzed_positions = []
    evaluation_history: List[Dict[str, Any]] = []

    for i, position in enumerate(positions):
        engine = position.get("engine") or {}
        classification: Optional[MoveClassification] = None

        if i == 0:
            classification = _start_classification()
        elif position.get("san_move"):
            prev_engine = positions[i - 1].get("engine") or {}
            mover_is_white = chess.Board(positions[i - 1]["fen"]).turn == chess.WHITE
            # Every rating-dependent rule for this move uses the mover's own rating.
            mover_elo = ratings["white"] if mover_is_white else ratings["black"]

            # Opponent-error detection feeds "Miss". Chess.com scales Miss by the
            # rating of the player who failed to capitalize, i.e. the mover.
            opponent_made_error = False
            if evaluation_history and engine.get("evaluation"):
                opponent_made_error = detect_opponent_error(
                    evaluation_history[-1], engine["evaluation"], mover_elo, i
                )
                if not opponent_made_error and len(evaluation_history) >= 3:
                    opponent_made_error = detect_pattern_based_error(
                        evaluation_history[-3:], engine["evaluation"], mover_elo, i
                    )

            try:
                chess.Move.from_uci(position["uci_move"])
                move_ok = True
            except Exception:
                move_ok = False

            if not move_ok:
                classification = _unknown_classification()
            elif _is_book(i, prev_engine, engine, mover_is_white):
                classification = _book_classification(i)
            else:
                try:
                    classification = classify_single_move(
                        positions[i - 1]["fen"], position["uci_move"], prev_engine, engine,
                        player_elo=mover_elo, opponent_made_error=opponent_made_error, move_number=i,
                    )
                except Exception:
                    classification = _unknown_classification()

        analyzed_position = {
            key: position.get(key)
            for key in ("ply", "move_number", "side_to_move", "fen", "san_move", "uci_move")
        }
        analyzed_position["analysis"] = engine
        if classification:
            analyzed_position["classification"] = classification_to_dict(classification)
        analyzed_positions.append(analyzed_position)

        if engine.get("evaluation"):
            evaluation_history.append(engine["evaluation"])
            if len(evaluation_history) > 4:
                evaluation_history.pop(0)

    classification_stats: Dict[str, int] = {}
    for pos in analyzed_positions:
        label = (pos.get("classification") or {}).get("label")
        if label:
            classification_stats[label] = classification_stats.get(label, 0) + 1

    return {
        "type": "pgn_comprehensive",
        "game_headers": game_headers,
        # Kept as a single number for older frontend code: the override if one
        # was given, otherwise White's rating. `ratings` has both sides.
        "player_elo": rating_override if rating_override is not None else ratings["white"],
        "ratings": ratings,
        "total_positions": len(analyzed_positions),
        "positions": analyzed_positions,
        "moves": [pos["san_move"] for pos in analyzed_positions if pos.get("san_move")],
        "starting_fen": analyzed_positions[0]["fen"] if analyzed_positions else None,
        "classification_stats": classification_stats,
        "classifier_version": CLASSIFIER_VERSION,
    }
