"""Load limits at the edge of the API (review S1, S2, B5).

- `InFlight`: at most N model-calling requests per learner at a time. A model call holds a
  server worker for up to a minute; without this, one learner (or a double-click on Next,
  B5) could pay twice and tie up the threadpool.
- `WriteRateLimit`: state-changing requests per IP per minute, with the `limits` library.
  Reads aren't counted: the map is polled while it grows.

Both count in this process's memory. With several server processes each counts its own;
Stage 2 moves them to Redis or the edge (NextSteps/Deployment).
"""

import threading
import uuid
from collections import Counter
from collections.abc import Iterator
from contextlib import contextmanager

from limits import RateLimitItemPerMinute
from limits.storage import MemoryStorage
from limits.strategies import MovingWindowRateLimiter


class Busy(Exception):
    """The learner already has as many model requests running as allowed."""


class InFlight:
    def __init__(self, per_learner: int) -> None:
        self._per_learner = per_learner
        self._lock = threading.Lock()
        self._running: Counter[uuid.UUID] = Counter()

    @contextmanager
    def hold(self, learner_id: uuid.UUID | None) -> Iterator[None]:
        if learner_id is None or self._per_learner <= 0:  # a visitor makes no model calls
            yield
            return
        with self._lock:
            if self._running[learner_id] >= self._per_learner:
                raise Busy("Still working on your last request. One moment, then try again.")
            self._running[learner_id] += 1
        try:
            yield
        finally:
            with self._lock:
                self._running[learner_id] -= 1
                if self._running[learner_id] <= 0:
                    del self._running[learner_id]


class WriteRateLimit:
    def __init__(self, per_minute: int) -> None:
        self._item = RateLimitItemPerMinute(per_minute) if per_minute > 0 else None
        self._limiter = MovingWindowRateLimiter(MemoryStorage())

    def allow(self, client_ip: str) -> bool:
        """Count one write from this address; False once it's over the limit (0: no limit)."""
        return self._item is None or self._limiter.hit(self._item, "writes", client_ip)
