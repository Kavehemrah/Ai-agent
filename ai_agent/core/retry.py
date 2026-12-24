"""Bounded retry policy for transient provider failures."""

import random
import time
from collections.abc import Callable

from ai_agent.core.errors import ProviderError


class RetryPolicy:
    def __init__(
        self,
        *,
        max_attempts: int = 3,
        base_delay: float = 1.0,
        max_delay: float = 8.0,
        sleep: Callable[[float], None] = time.sleep,
        jitter: Callable[[], float] = random.random,
    ) -> None:
        if max_attempts < 1:
            raise ValueError("max_attempts must be at least 1.")
        if base_delay < 0 or max_delay < 0:
            raise ValueError("Retry delays cannot be negative.")
        self.max_attempts = max_attempts
        self.base_delay = base_delay
        self.max_delay = max_delay
        self.sleep = sleep
        self.jitter = jitter

    def run(self, operation: Callable[[], str]) -> str:
        for attempt in range(self.max_attempts):
            try:
                return operation()
            except ProviderError as error:
                if not error.transient or attempt == self.max_attempts - 1:
                    raise
                if error.retry_after is not None:
                    delay = min(max(0.0, error.retry_after), self.max_delay)
                else:
                    exponential = min(self.base_delay * (2**attempt), self.max_delay)
                    delay = min(exponential * (0.8 + 0.4 * self.jitter()), self.max_delay)
                self.sleep(delay)
        raise RuntimeError("Retry loop exited unexpectedly.")
