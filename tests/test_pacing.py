import pytest
from incident_rag.pacing import Pacer


class FakeClock:
    def __init__(self) -> None:
        self.now = 1000.0
        self.sleeps: list[float] = []

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


def _pacer(clock: FakeClock, rpm: int = 20, tpm: int = 6000, budget: int = 150_000) -> Pacer:
    return Pacer(rpm, tpm, budget, clock=clock, sleep=clock.sleep)


def test_requests_wait_for_the_oldest_call_to_leave_the_minute_window() -> None:
    clock = FakeClock()
    pacer = _pacer(clock, rpm=2)

    for _ in range(3):
        pacer.wait_for(10)
        pacer.record(10)

    assert clock.sleeps == [60.0]


def test_next_call_waits_when_estimate_would_exceed_the_token_window() -> None:
    clock = FakeClock()
    pacer = _pacer(clock, tpm=6000)
    pacer.wait_for(1000)
    pacer.record(4000)  # reported usage, not the estimate, fills the window
    clock.now += 10

    pacer.wait_for(1900)  # 4000 + 1900 <= 6000: no wait
    pacer.record(1900)
    assert clock.sleeps == []

    pacer.wait_for(200)  # 5900 + 200 > 6000: wait until the first call expires
    assert clock.sleeps == [50.0]


def test_oversized_estimate_still_runs_when_the_window_is_empty() -> None:
    clock = FakeClock()
    pacer = _pacer(clock, tpm=1000)

    pacer.wait_for(5000)

    assert clock.sleeps == []


def test_daily_budget_is_reached_by_reported_usage() -> None:
    clock = FakeClock()
    pacer = _pacer(clock, budget=5000)
    pacer.wait_for(1000)
    pacer.record(3000)

    assert not pacer.budget_reached(2000)
    assert pacer.budget_reached(2001)


def test_from_env_reads_limits_and_falls_back_on_bad_values(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("EVAL_REQUESTS_PER_MINUTE", "7")
    monkeypatch.setenv("EVAL_TOKENS_PER_MINUTE", "oops")
    monkeypatch.delenv("EVAL_DAILY_TOKEN_BUDGET", raising=False)

    pacer = Pacer.from_env()

    assert (pacer.requests_per_minute, pacer.tokens_per_minute, pacer.daily_token_budget) == (
        7,
        6000,
        150_000,
    )
