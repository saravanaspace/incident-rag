"""Sequential pacing of provider calls by a sliding one-minute window and a daily budget."""

from __future__ import annotations

import os
import time
from collections import deque
from collections.abc import Callable

WINDOW_SECONDS = 60.0
DEFAULT_REQUESTS_PER_MINUTE = 20
DEFAULT_TOKENS_PER_MINUTE = 6_000
DEFAULT_DAILY_TOKEN_BUDGET = 150_000


def _env_int(name: str, default: int) -> int:
    try:
        value = int(os.getenv(name, "").strip())
    except ValueError:
        return default
    return value if value > 0 else default


def estimate_tokens(*texts: str) -> int:
    """Rough size of a call: characters divided by four."""
    return -(-sum(len(t) for t in texts) // 4)


class Pacer:
    def __init__(
        self,
        requests_per_minute: int = DEFAULT_REQUESTS_PER_MINUTE,
        tokens_per_minute: int = DEFAULT_TOKENS_PER_MINUTE,
        daily_token_budget: int = DEFAULT_DAILY_TOKEN_BUDGET,
        *,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.requests_per_minute = requests_per_minute
        self.tokens_per_minute = tokens_per_minute
        self.daily_token_budget = daily_token_budget
        self._clock = clock
        self._sleep = sleep
        self._window: deque[list[float]] = deque()  # [started_at, tokens]
        self._used = 0

    @classmethod
    def from_env(
        cls,
        *,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> Pacer:
        return cls(
            _env_int("EVAL_REQUESTS_PER_MINUTE", DEFAULT_REQUESTS_PER_MINUTE),
            _env_int("EVAL_TOKENS_PER_MINUTE", DEFAULT_TOKENS_PER_MINUTE),
            _env_int("EVAL_DAILY_TOKEN_BUDGET", DEFAULT_DAILY_TOKEN_BUDGET),
            clock=clock,
            sleep=sleep,
        )

    @property
    def tokens_used(self) -> int:
        return self._used

    def add_used(self, tokens: int) -> None:
        """Count tokens spent earlier today (by previous runs) against the daily budget."""
        self._used += tokens

    def budget_reached(self, estimate: int) -> bool:
        return self._used + estimate > self.daily_token_budget

    def wait_for(self, estimate: int) -> None:
        """Block until a call of the estimated size fits the window, then open it."""
        while True:
            now = self._clock()
            while self._window and now - self._window[0][0] >= WINDOW_SECONDS:
                self._window.popleft()
            in_window = sum(tokens for _, tokens in self._window)
            fits = len(self._window) < self.requests_per_minute and (
                not self._window or in_window + estimate <= self.tokens_per_minute
            )
            if fits:
                self._window.append([now, estimate])
                return
            self._sleep(self._window[0][0] + WINDOW_SECONDS - now)

    def record(self, tokens: int | None) -> None:
        """Replace the open call's estimate with reported usage and count it against the budget."""
        if tokens is None:
            tokens = int(self._window[-1][1])
        self._window[-1][1] = tokens
        self._used += tokens
