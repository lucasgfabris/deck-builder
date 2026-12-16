from deckbuilder.ingest.http import RateLimitedClient


class FakeClock:
    def __init__(self) -> None:
        self.now = 0.0
        self.sleeps: list[float] = []

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


def make_client(clock: FakeClock | None = None) -> RateLimitedClient:
    clock = clock or FakeClock()
    return RateLimitedClient(sleep=clock.sleep, clock=clock)
