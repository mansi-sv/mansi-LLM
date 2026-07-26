"""
Minimal in-memory token-bucket rate limiter, keyed per user_id.

Good enough for a single-replica demo. For multi-replica production use,
swap the in-memory dict for Redis (INCR + EXPIRE or a Lua-based bucket) so
limits are enforced consistently across pods - noted in the README as a
"next step" so it's an honest representation of the state of the project.
"""

import time
import threading
from collections import defaultdict


class TokenBucketRateLimiter:
    def __init__(self, capacity: int, refill_per_sec: float):
        self.capacity = capacity
        self.refill_per_sec = refill_per_sec
        self._buckets: dict[str, tuple[float, float]] = defaultdict(lambda: (capacity, time.monotonic()))
        self._lock = threading.Lock()

    def allow(self, key: str) -> bool:
        with self._lock:
            tokens, last = self._buckets[key]
            now = time.monotonic()
            elapsed = now - last
            tokens = min(self.capacity, tokens + elapsed * self.refill_per_sec)

            if tokens < 1:
                self._buckets[key] = (tokens, now)
                return False

            tokens -= 1
            self._buckets[key] = (tokens, now)
            return True
