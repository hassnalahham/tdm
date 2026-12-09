"""Token-bucket speed limiter shared by any number of connections."""

from __future__ import annotations

import asyncio
import time


class TokenBucket:
    def __init__(self, rate: float = 0) -> None:
        self.rate = float(rate)  # bytes per second; 0 = unlimited
        self._tokens = 0.0
        self._last = time.monotonic()

    @property
    def enabled(self) -> bool:
        return self.rate > 0

    def set_rate(self, rate: float) -> None:
        self.rate = float(max(0, rate))
        self._tokens = 0.0
        self._last = time.monotonic()

    async def consume(self, n: int) -> None:
        if self.rate <= 0:
            return
        now = time.monotonic()
        burst = self.rate * 0.25
        self._tokens = min(burst, self._tokens + (now - self._last) * self.rate)
        self._last = now
        self._tokens -= n
        if self._tokens < 0:
            await asyncio.sleep(-self._tokens / self.rate)
