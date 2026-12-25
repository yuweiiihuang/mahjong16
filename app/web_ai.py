"""Bounded background decisions; workers receive visible observations, never live tables."""
from __future__ import annotations

from concurrent.futures import Future, ThreadPoolExecutor
from copy import deepcopy
from dataclasses import dataclass
import logging
from math import inf
import threading
import time

from bots.policies import Strategy


@dataclass
class Search:
    """One cancellable decision with a deadline including time spent in the queue."""

    future: Future
    cancelled: threading.Event
    deadline: float = inf

    def cancel(self) -> None:
        """Drop the decision if it is still queued; running work finishes and is ignored."""
        self.cancelled.set()

    def expired(self) -> bool:
        """Report a decision that did not finish in time."""
        return not self.future.done() and time.monotonic() >= self.deadline


class AdvancedAI:
    """Run one shared strategy off the request threads, with bounded waiting work."""

    def __init__(self, strategy: Strategy, *, timeout: float = 2.0, capacity: int = 32) -> None:
        self.strategy = strategy
        self.timeout = timeout
        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix='seat-ai')
        self.slots = threading.BoundedSemaphore(capacity)
        self.lock = threading.Lock()
        self.closed = False

    def submit(self, observation: dict) -> Search | None:
        """Accept bounded work without waiting; None means the queue is full or closed."""
        with self.lock:
            if self.closed or not self.slots.acquire(blocking=False):
                return None
            cancelled = threading.Event()
            deadline = time.monotonic() + self.timeout
            future = self.executor.submit(
                self._choose, deepcopy(observation), cancelled, deadline)
        future.add_done_callback(lambda _: self.slots.release())
        return Search(future, cancelled, deadline)

    def _choose(self, observation: dict, cancelled: threading.Event, deadline: float) -> dict:
        if cancelled.is_set() or time.monotonic() >= deadline:
            raise TimeoutError('Decision cancelled or deadline exceeded')
        action = self.strategy.choose(observation)
        if time.monotonic() >= deadline:  # A table may only poll after the late result is ready.
            raise TimeoutError('Decision finished after its deadline')
        return action

    def close(self) -> None:
        """Drop queued decisions and wait for the running one before shutdown."""
        with self.lock:
            self.closed = True
        self.executor.shutdown(wait=True, cancel_futures=True)


def load_advanced_ai() -> AdvancedAI | None:
    """Load the built-in model; a missing, altered or unusable one only disables advanced AI."""
    try:
        from bots.neural import NeuralStrategy  # NumPy itself can fail on unsupported CPUs.
        return AdvancedAI(NeuralStrategy())
    except Exception:
        logging.exception('Advanced AI is disabled; its seats will use the standard AI')
        return None
