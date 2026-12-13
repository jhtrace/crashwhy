"""Debugger work off the UI thread.

Every question the window asks a backend (a stack, memory, a command) can take from a
millisecond to minutes, so none of it runs on the thread that paints. A :class:`Jobs` runs
each call on a worker thread and hands the answer back on the UI thread, where the caller's
callback can touch widgets. One debugger answers one command at a time anyway, so a single
worker keeps calls in the order they were asked and never piles threads up behind a lock.
"""

from __future__ import annotations

import itertools
import time
from typing import Any, Callable, Dict, Optional, Tuple

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal


class _Relay(QObject):
    finished = Signal(int, bool, object)


class _Task(QRunnable):
    def __init__(self, job_id: int, fn: Callable[[], Any], relay: _Relay):
        super().__init__()
        self.job_id, self.fn, self.relay = job_id, fn, relay
        self.setAutoDelete(True)

    def run(self) -> None:
        try:
            result, ok = self.fn(), True
        except Exception as e:  # handed to the caller's on_error, on the UI thread
            result, ok = e, False
        self.relay.finished.emit(self.job_id, ok, result)


class Jobs(QObject):
    """``submit(fn, on_done, on_error)``: run ``fn()`` on the worker, then the callback here."""

    busy_changed = Signal(int, float)  # jobs waiting or running, seconds the oldest has taken

    def __init__(self, parent: Optional[QObject] = None, threads: int = 1):
        super().__init__(parent)
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(threads)
        # Long work that must not hold up the questions behind it (the triage, on a debugger
        # of its own) runs here instead.
        self.aside = QThreadPool(self)
        self.aside.setMaxThreadCount(1)
        self.relay = _Relay()
        self.relay.finished.connect(self._finished)
        self.ids = itertools.count(1)
        self.pending: Dict[int, Tuple[Callable, Optional[Callable], float]] = {}
        self.aside_ids: set = set()

    def submit(self, fn: Callable[[], Any], on_done: Callable[[Any], None],
               on_error: Optional[Callable[[Exception], None]] = None, aside: bool = False,
               urgent: bool = False) -> int:
        """``urgent``: something the person just asked for (memory, a command) goes ahead of
        the frame panes still queued, instead of waiting behind them."""
        job_id = next(self.ids)
        self.pending[job_id] = (on_done, on_error, time.monotonic())
        if aside:
            self.aside_ids.add(job_id)
        (self.aside if aside else self.pool).start(_Task(job_id, fn, self.relay), 10 if urgent else 0)
        self._report()
        return job_id

    def _finished(self, job_id: int, ok: bool, result: Any) -> None:
        on_done, on_error, _ = self.pending.pop(job_id, (None, None, 0))
        self.aside_ids.discard(job_id)
        self._report()
        if ok and on_done:
            on_done(result)
        elif not ok and on_error:
            on_error(result)

    def oldest(self, aside: bool = False) -> float:
        """Seconds the oldest job has taken: of the main queue, or of the aside one."""
        now = time.monotonic()
        return now - min((t for i, (_, _, t) in self.pending.items() if (i in self.aside_ids) == aside),
                         default=now)

    def waiting(self, aside: bool = False) -> int:
        return sum(1 for i in self.pending if (i in self.aside_ids) == aside)

    def _report(self) -> None:
        self.busy_changed.emit(len(self.pending), self.oldest())

    def wait(self, msecs: int = -1) -> bool:
        """For tests and shutdown: let the worker finish what it has."""
        return self.pool.waitForDone(msecs) and self.aside.waitForDone(msecs)
