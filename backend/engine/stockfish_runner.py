"""
Pooled Stockfish engine access (via python-chess's UCI driver).

Starting a Stockfish process is expensive, so we keep a small pool of
long-lived engines and hand them out one caller at a time (an engine is not
safe to share between threads).

Evaluations are returned as {"type": "cp" | "mate", "value": int} from
White's point of view (positive = good for White). For mate, `value` is the
number of moves to mate, positive if White mates. A position that is already
checkmate is reported as {"type": "mate", "value": 0, "winner": "white"|"black"}.
"""

import logging
import os
import queue
import threading
from contextlib import contextmanager
from typing import Any, Dict, Iterator, List, Optional

import chess
import chess.engine

from core.config import settings

logger = logging.getLogger(__name__)

# Dynamically resolve binary path
STOCKFISH_PATH = os.path.join(os.path.dirname(__file__), "bin", "stockfish")


class EngineUnavailableError(RuntimeError):
    """Raised when no engine could be acquired before the timeout."""


class StockfishPool:
    def __init__(self, path: str, size: int):
        self._path = path
        self._size = max(1, size)
        self._idle: "queue.Queue[chess.engine.SimpleEngine]" = queue.Queue()
        self._created = 0
        self._lock = threading.Lock()

    @property
    def size(self) -> int:
        return self._size

    def _new_engine(self) -> chess.engine.SimpleEngine:
        if not os.path.exists(self._path):
            raise FileNotFoundError(f"Stockfish binary not found at {self._path}")
        engine = chess.engine.SimpleEngine.popen_uci(self._path)
        engine.configure({"Threads": 1, "Hash": 64})
        return engine

    def _acquire(self, timeout: float) -> chess.engine.SimpleEngine:
        # Reuse an idle engine if there is one.
        try:
            return self._idle.get_nowait()
        except queue.Empty:
            pass

        # Otherwise grow the pool lazily up to its size limit.
        with self._lock:
            can_create = self._created < self._size
            if can_create:
                self._created += 1
        if can_create:
            try:
                return self._new_engine()
            except Exception:
                with self._lock:
                    self._created -= 1
                raise

        # Pool is full: wait for another caller to give one back.
        try:
            return self._idle.get(timeout=timeout)
        except queue.Empty:
            raise EngineUnavailableError("All chess engines are busy, try again shortly")

    def _discard(self, engine: chess.engine.SimpleEngine) -> None:
        with self._lock:
            self._created -= 1
        try:
            engine.quit()
        except Exception:
            try:
                engine.close()
            except Exception:
                pass

    @contextmanager
    def engine(self, timeout: Optional[float] = None) -> Iterator[chess.engine.SimpleEngine]:
        timeout = settings.STOCKFISH_ACQUIRE_TIMEOUT_SECONDS if timeout is None else timeout
        engine = self._acquire(timeout)
        try:
            yield engine
        except Exception:
            # The process may be dead or mid-search; don't hand it to the next caller.
            self._discard(engine)
            raise
        else:
            self._idle.put(engine)

    def close(self) -> None:
        while True:
            try:
                engine = self._idle.get_nowait()
            except queue.Empty:
                break
            self._discard(engine)


engine_pool = StockfishPool(path=STOCKFISH_PATH, size=settings.STOCKFISH_POOL_SIZE)


def score_to_eval(score: chess.engine.PovScore, board: chess.Board) -> Dict[str, Any]:
    """Convert a python-chess score to our White-POV evaluation dict."""
    white = score.white()
    if white.is_mate():
        mate = white.mate()
        if mate == 0:
            # Side to move is checkmated.
            return {"type": "mate", "value": 0, "winner": "black" if board.turn == chess.WHITE else "white"}
        return {"type": "mate", "value": mate}
    return {"type": "cp", "value": white.score()}


def _terminal_eval(board: chess.Board) -> Optional[Dict[str, Any]]:
    """Evaluation for positions with no legal moves (engines don't search these)."""
    if board.is_checkmate():
        return {"type": "mate", "value": 0, "winner": "black" if board.turn == chess.WHITE else "white"}
    if board.is_stalemate() or board.is_insufficient_material():
        return {"type": "cp", "value": 0}
    return None


def engine_limit(depth: Optional[int] = None) -> chess.engine.Limit:
    """Search limit for every analysis: a node budget (STOCKFISH_NODES > 0,
    predictable cost per position, as Lichess fishnet and Chess.com do), else
    a fixed depth (STOCKFISH_DEPTH). An explicit `depth` argument wins."""
    if depth:
        return chess.engine.Limit(depth=depth)
    if settings.STOCKFISH_NODES > 0:
        return chess.engine.Limit(nodes=settings.STOCKFISH_NODES)
    return chess.engine.Limit(depth=settings.STOCKFISH_DEPTH)


def engine_limit_description() -> Dict[str, int]:
    """The active search limit, recorded with stored engine data."""
    if settings.STOCKFISH_NODES > 0:
        return {"nodes": settings.STOCKFISH_NODES}
    return {"depth": settings.STOCKFISH_DEPTH}


def analyze_with_engine(
    engine: chess.engine.SimpleEngine,
    fen: str,
    multipv: int = 1,
    depth: Optional[int] = None,
    game: Any = None,
) -> Dict[str, Any]:
    """Evaluate a position on a specific engine (the caller holds it).

    `game` identifies the game being analyzed: python-chess clears the engine's
    hash (ucinewgame) only when it changes, so positions of the same game
    analyzed on one engine share hash entries.

    Returns {"best_move", "evaluation", "lines": [{"move", "evaluation"}, ...],
    "depth", "seldepth", "nodes"}; `evaluation` is the best line's score.
    """
    board = chess.Board(fen)
    terminal = _terminal_eval(board)
    if terminal is not None:
        return {"best_move": None, "evaluation": terminal, "lines": []}

    infos = engine.analyse(board, engine_limit(depth), multipv=multipv, game=game)
    if isinstance(infos, dict):  # multipv=1 may return a single dict
        infos = [infos]
    lines: List[Dict[str, Any]] = []
    for info in infos:
        pv = info.get("pv") or []
        if not pv or "score" not in info:
            continue
        lines.append({"move": pv[0].uci(), "evaluation": score_to_eval(info["score"], board)})

    if not lines:
        raise RuntimeError("Engine returned no principal variation")
    top = infos[0]
    return {
        "best_move": lines[0]["move"],
        "evaluation": lines[0]["evaluation"],
        "lines": lines,
        "depth": top.get("depth"),
        "seldepth": top.get("seldepth"),
        "nodes": top.get("nodes"),
    }


def analyze_position(fen: str, multipv: int = 1, depth: Optional[int] = None) -> Dict[str, Any]:
    """Evaluate a position on any free pooled engine. Blocking: call from a
    worker thread, not the event loop. See analyze_with_engine for the result."""
    board = chess.Board(fen)
    terminal = _terminal_eval(board)
    if terminal is not None:
        return {"best_move": None, "evaluation": terminal, "lines": []}
    try:
        with engine_pool.engine() as engine:
            return analyze_with_engine(engine, fen, multipv, depth)
    except (FileNotFoundError, EngineUnavailableError):
        raise
    except Exception as e:
        logger.exception("Stockfish analysis failed for FEN %s", fen)
        raise RuntimeError(f"Failed to run analysis: {e}") from e


def run_stockfish_analysis(fen: str) -> Dict[str, Any]:
    """Evaluate a position: {"best_move", "evaluation"}. Blocking."""
    result = analyze_position(fen, multipv=1)
    return {"best_move": result["best_move"], "evaluation": result["evaluation"]}
