"""In-memory limits for the WhatsApp channel. Correct only while the service runs ONE instance (the same rule as the scan guard and the
duplicate-order guard): a second instance would have its own counters and its own memory of seen messages."""

from __future__ import annotations

import threading
import time
from collections import deque
from collections.abc import Callable


class SlidingLimiter:
    """At most `limit` hits per `window` seconds per key. check() records a hit and returns True, or returns False and records nothing."""

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._lock = threading.Lock()
        self._hits: dict[str, deque[float]] = {}

    def check(self, key: str, limit: int, window: float) -> bool:
        now = self._clock()
        with self._lock:
            hits = self._hits.setdefault(key, deque())
            while hits and hits[0] <= now - window:
                hits.popleft()
            if len(hits) >= limit:
                return False
            hits.append(now)
            if len(self._hits) > 5000:
                self._sweep(now, window)
            return True

    def _sweep(self, now: float, window: float) -> None:
        for key in [k for k, h in self._hits.items() if not h or h[-1] <= now - window]:
            del self._hits[key]

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


class SeenIds:
    """Remembers message ids for `ttl` seconds so a delivery Meta repeats is handled once. Bounded: the oldest are dropped past `cap`."""

    def __init__(self, ttl: float = 24 * 3600.0, cap: int = 20000, clock: Callable[[], float] = time.monotonic) -> None:
        self._ttl, self._cap, self._clock = ttl, cap, clock
        self._lock = threading.Lock()
        self._seen: dict[str, float] = {}

    def first_time(self, message_id: str) -> bool:
        """True the first time an id is offered within its TTL, False after that."""
        now = self._clock()
        with self._lock:
            expiry = self._seen.get(message_id)
            if expiry is not None and expiry > now:
                return False
            self._seen[message_id] = now + self._ttl
            if len(self._seen) > self._cap:
                for key in [k for k, e in self._seen.items() if e <= now] or list(self._seen)[: len(self._seen) - self._cap]:
                    del self._seen[key]
            return True

    def reset(self) -> None:
        with self._lock:
            self._seen.clear()
