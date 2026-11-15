"""
Pooled Stockfish engine access.

Starting a Stockfish process is expensive, and a full game analysis makes
two or three engine calls per position. Instead of spawning a process per
call, we keep a small pool of long-lived engines and hand them out one
caller at a time (a Stockfish instance is not safe to share between threads).
"""

import logging
import os
import queue
import threading
from contextlib import contextmanager
from typing import Iterator, Optional

from stockfish import Stockfish

from core.config import settings

logger = logging.getLogger(__name__)

# Dynamically resolve binary path
STOCKFISH_PATH = os.path.join(os.path.dirname(__file__), "bin", "stockfish")


class EngineUnavailableError(RuntimeError):
    """Raised when no engine could be acquired before the timeout."""


class StockfishPool:
    def __init__(self, path: str, size: int, depth: int):
        self._path = path
        self._size = max(1, size)
        self._depth = depth
        self._idle: "queue.Queue[Stockfish]" = queue.Queue()
        self._created = 0
        self._lock = threading.Lock()

    def _new_engine(self) -> Stockfish:
        if not os.path.exists(self._path):
            raise FileNotFoundError(f"Stockfish binary not found at {self._path}")
        return Stockfish(path=self._path, depth=self._depth)

    def _acquire(self, timeout: float) -> Stockfish:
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

    def _discard(self, engine: Stockfish) -> None:
        with self._lock:
            self._created -= 1
        _quit(engine)

    @contextmanager
    def engine(self, timeout: Optional[float] = None) -> Iterator[Stockfish]:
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


def _quit(engine: Stockfish) -> None:
    # stockfish==3.28 has no public quit method; this is what its __del__ does.
    try:
        engine._put("quit")
        engine._stockfish.wait(timeout=2)
    except Exception:
        try:
            engine._stockfish.kill()
        except Exception:
            pass


engine_pool = StockfishPool(
    path=STOCKFISH_PATH,
    size=settings.STOCKFISH_POOL_SIZE,
    depth=settings.STOCKFISH_DEPTH,
)


def run_stockfish_analysis(fen: str):
    """Evaluate a position. Blocking: call from a worker thread, not the event loop."""
    try:
        with engine_pool.engine() as stockfish:
            stockfish.set_fen_position(fen)
            best_move = stockfish.get_best_move()
            evaluation = stockfish.get_evaluation()
    except (FileNotFoundError, EngineUnavailableError):
        raise
    except Exception as e:
        logger.exception("Stockfish analysis failed for FEN %s", fen)
        raise RuntimeError(f"Failed to run analysis: {e}") from e

    return {
        "best_move": best_move,
        "evaluation": evaluation,
    }
