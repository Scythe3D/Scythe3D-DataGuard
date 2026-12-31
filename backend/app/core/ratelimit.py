"""In-memory sliding-window rate limiting.

Suitable for this single-process deployment: counters live in process
memory, reset on restart, and do not coordinate across workers. That is a
documented limitation, not a bug — the apps run as one uvicorn worker per
systemd unit. Keys should be user IDs where the caller is authenticated and
client IPs otherwise.
"""

from __future__ import annotations

import threading
import time
from collections import defaultdict, deque


class SlidingWindowRateLimiter:
    def __init__(self, max_keys: int = 10_000) -> None:
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()
        self._max_keys = max_keys

    def retry_after(self, key: str, limit: int, window_seconds: float) -> float | None:
        """Record a hit for ``key``.

        Returns ``None`` when the request is allowed, otherwise the number of
        seconds until the oldest hit in the window expires.
        """
        now = time.monotonic()
        with self._lock:
            hits = self._hits[key]
            while hits and now - hits[0] > window_seconds:
                hits.popleft()
            if len(hits) >= limit:
                return max(1.0, window_seconds - (now - hits[0]))
            hits.append(now)
            self._prune(now)
            return None

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()

    def _prune(self, now: float) -> None:
        if len(self._hits) <= self._max_keys:
            return
        for key in [k for k, v in self._hits.items() if not v]:
            del self._hits[key]
        if len(self._hits) > self._max_keys:
            # Hard cap: drop oldest-created keys deterministically.
            for key in list(self._hits)[: len(self._hits) - self._max_keys]:
                del self._hits[key]


limiter = SlidingWindowRateLimiter()
