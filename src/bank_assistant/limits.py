"""In-memory rate limits for a public demo.

Client addresses are only held in memory as keys and are never logged. The
counters belong to one process, so run the app with a single worker.
"""

from __future__ import annotations

import threading
import time
from collections import deque
from typing import Callable

MINUTE, DAY = 60.0, 86_400.0
MAX_CLIENTS = 10_000


class RateLimiter:
    """Sliding-window limits: per client per minute, per client per day, and
    for everyone together per day. A limit of 0 turns that check off."""

    def __init__(self, per_minute: int, per_day: int, total_per_day: int, clock: Callable[[], float] = time.monotonic):
        self.per_minute, self.per_day, self.total_per_day = per_minute, per_day, total_per_day
        self.clock = clock
        self._clients: dict[str, deque[float]] = {}
        self._all: deque[float] = deque()
        self._lock = threading.Lock()

    def check(self, client: str) -> tuple[str, int] | None:
        """Count one request. Returns None if it is allowed, otherwise which
        limit was hit ("minute", "day" or "total") and seconds to wait."""
        with self._lock:
            now = self.clock()
            self._expire(self._all, now)
            if self.total_per_day and len(self._all) >= self.total_per_day:
                return "total", self._wait(self._all[0], DAY, now)

            hits = self._clients.get(client, deque())
            self._expire(hits, now)
            if self.per_day and len(hits) >= self.per_day:
                return "day", self._wait(hits[0], DAY, now)
            if self.per_minute and len(hits) >= self.per_minute and now - hits[-self.per_minute] < MINUTE:
                return "minute", self._wait(hits[-self.per_minute], MINUTE, now)

            if client not in self._clients and len(self._clients) >= MAX_CLIENTS:
                self._drop_idle(now)
            hits.append(now)
            self._clients[client] = hits
            self._all.append(now)
            return None

    @staticmethod
    def _expire(hits: deque[float], now: float) -> None:
        while hits and now - hits[0] >= DAY:
            hits.popleft()

    @staticmethod
    def _wait(oldest: float, window: float, now: float) -> int:
        return max(1, int(oldest + window - now) + 1)

    def _drop_idle(self, now: float) -> None:
        self._clients = {k: h for k, h in self._clients.items() if h and now - h[-1] < DAY}
        while len(self._clients) >= MAX_CLIENTS:  # still full: forget the longest-known client
            self._clients.pop(next(iter(self._clients)))


def client_address(peer: str | None, forwarded_for: str | None, trusted_proxies: int) -> str:
    """The address to rate-limit. X-Forwarded-For can be forged by the caller,
    so it is only used when the app is told how many proxies sit in front of
    it, and then only the entry that the outermost of those proxies added."""
    if trusted_proxies > 0 and forwarded_for:
        hops = [h.strip() for h in forwarded_for.split(",") if h.strip()]
        if len(hops) >= trusted_proxies:
            return hops[-trusted_proxies]
    return peer or "unknown"
