"""Thread-safe token-bucket rate limiter, one bucket per source."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable


class TokenBucket:
    """Allows ``rate`` calls per second on average with bursts up to ``capacity``."""

    def __init__(
        self,
        rate: float,
        capacity: float | None = None,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        if rate <= 0:
            raise ValueError("rate must be positive")
        self.rate = rate
        self.capacity = capacity if capacity is not None else max(1.0, rate)
        self._tokens = self.capacity
        self._clock = clock
        self._sleep = sleep
        self._last = clock()
        self._lock = threading.Lock()

    def _refill(self) -> None:
        now = self._clock()
        self._tokens = min(self.capacity, self._tokens + (now - self._last) * self.rate)
        self._last = now

    def acquire(self) -> float:
        """Block until a token is available. Returns the seconds waited."""
        waited = 0.0
        while True:
            with self._lock:
                self._refill()
                if self._tokens >= 1:
                    self._tokens -= 1
                    return waited
                delay = (1 - self._tokens) / self.rate
            self._sleep(delay)
            waited += delay


class RateLimits:
    """Named buckets. Defaults stay well below each source's published limits."""

    DEFAULTS: dict[str, tuple[float, float]] = {
        "sec": (5.0, 5.0),  # SEC asks for at most 10 requests per second
        "fred": (2.0, 4.0),
        "treasury": (1.0, 2.0),
        "yahoo": (2.0, 4.0),
    }

    def __init__(self) -> None:
        self._buckets: dict[str, TokenBucket] = {}
        self._lock = threading.Lock()

    def bucket(self, name: str) -> TokenBucket:
        with self._lock:
            if name not in self._buckets:
                rate, cap = self.DEFAULTS.get(name, (2.0, 2.0))
                self._buckets[name] = TokenBucket(rate, cap)
            return self._buckets[name]

    def acquire(self, name: str) -> float:
        return self.bucket(name).acquire()
