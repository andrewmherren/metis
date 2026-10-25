"""Load limits at the edge of the API (review S1, S2, B5).

- `InFlight`: at most N model-calling requests per learner at a time. A model call holds a
  server worker for up to a minute; without this, one learner (or a double-click on Next,
  B5) could pay twice and tie up the threadpool.
- `WriteRateLimit`: state-changing requests per IP per minute, with the `limits` library.
  Reads aren't counted: the map is polled while it grows.

- `FailureLimit`: rejected sign-in tokens per address (review S21).
- `DailyLimit`: new anonymous learners per address per day (review S20).

All count in this process's memory. With several server processes each counts its own;
Stage 2 moves them to Redis or the edge (next-steps/deployment).
"""

import ipaddress
import threading
import uuid
from collections import Counter
from collections.abc import Iterator
from contextlib import contextmanager

from fastapi import Request
from limits import RateLimitItemPerDay, RateLimitItemPerMinute
from limits.storage import MemoryStorage
from limits.strategies import MovingWindowRateLimiter

from app.config import get_settings
from app.errors import AppError, ErrorCode


class Busy(AppError):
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
                raise Busy(ErrorCode.BUSY)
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


class FailureLimit:
    """Failures per address per minute; past the limit the address is refused until the
    window moves on. Only failures count, so a learner with a good token never notices."""

    def __init__(self, per_minute: int) -> None:
        self._item = RateLimitItemPerMinute(per_minute)
        self.reset()

    def reset(self) -> None:
        self._limiter = MovingWindowRateLimiter(MemoryStorage())

    def allowed(self, address: str) -> bool:
        return self._limiter.test(self._item, "failures", address)

    def failed(self, address: str) -> None:
        self._limiter.hit(self._item, "failures", address)


class DailyLimit:
    def __init__(self, per_day: int) -> None:
        self._item = RateLimitItemPerDay(per_day) if per_day > 0 else None
        self._limiter = MovingWindowRateLimiter(MemoryStorage())

    def allow(self, address: str) -> bool:
        """Count one; False once it's over the limit (0: no limit)."""
        return self._item is None or self._limiter.hit(self._item, "daily", address)


def limit_key(address: str) -> str:
    """The address limits count against: IPv4 as it is, IPv6 as its /64 (review S20)."""
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return address
    if ip.version == 6:
        return str(ipaddress.ip_network(f"{ip}/64", strict=False))
    return str(ip)


def client_address(request: Request) -> str:
    """Who to count a request against. Behind CloudFront every connection comes from
    CloudFront, so the learner's address is the one it reports, or everyone would share one
    limit (D41); only CloudFront can reach the server, so nobody else can set that header.
    An IPv6 address counts as its /64: one connection usually has all of it (review S20)."""
    address = request.client.host if request.client else "unknown"
    if get_settings().client_address_from == "cloudfront":
        viewer = request.headers.get("cloudfront-viewer-address")  # "ip:port"; IPv6 unbracketed
        if viewer:
            address = viewer.rsplit(":", 1)[0]
    return limit_key(address)
