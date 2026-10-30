from osint.ratelimit import RateLimiter


class FakeClock:
    def __init__(self) -> None:
        self.now = 0.0
        self.sleeps: list[float] = []

    def time(self) -> float:
        return self.now

    async def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


async def test_spaces_calls_to_respect_rpm() -> None:
    clock = FakeClock()
    limiter = RateLimiter(rpm=60, clock=clock.time, sleep=clock.sleep)
    for _ in range(3):
        await limiter.wait()
    assert clock.sleeps == [1.0, 1.0]


async def test_no_wait_when_calls_are_already_spaced() -> None:
    clock = FakeClock()
    limiter = RateLimiter(rpm=60, clock=clock.time, sleep=clock.sleep)
    await limiter.wait()
    clock.now += 5
    await limiter.wait()
    assert clock.sleeps == []
