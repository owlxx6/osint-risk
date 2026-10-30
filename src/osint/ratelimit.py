"""Espacement des appels sortants (quota gratuit Gemini, politique d'usage Nominatim)."""

import asyncio
import time
from collections.abc import Awaitable, Callable


class RateLimiter:
    """Au plus `rpm` appels par minute, espacés régulièrement."""

    def __init__(
        self,
        rpm: int,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self.interval = 60.0 / rpm
        self._clock = clock
        self._sleep = sleep
        self._next_slot = 0.0
        self._lock = asyncio.Lock()

    async def wait(self) -> None:
        async with self._lock:
            now = self._clock()
            if now < self._next_slot:
                await self._sleep(self._next_slot - now)
                now = self._next_slot
            self._next_slot = now + self.interval
