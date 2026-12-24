import pytest

from ai_agent.core.errors import ProviderError
from ai_agent.core.retry import RetryPolicy


def test_retry_succeeds_after_transient_failure():
    outcomes = [ProviderError("busy", transient=True), "ok"]
    delays = []

    def operation():
        outcome = outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    policy = RetryPolicy(sleep=delays.append, jitter=lambda: 0.5)
    assert policy.run(operation) == "ok"
    assert delays == [1.0]


def test_retry_exhaustion_raises_last_error():
    calls = 0

    def operation():
        nonlocal calls
        calls += 1
        raise ProviderError("still unavailable", transient=True)

    policy = RetryPolicy(max_attempts=2, sleep=lambda _: None, jitter=lambda: 0.5)
    with pytest.raises(ProviderError, match="still unavailable"):
        policy.run(operation)
    assert calls == 2


def test_permanent_error_is_not_retried():
    calls = 0

    def operation():
        nonlocal calls
        calls += 1
        raise ProviderError("bad request", transient=False)

    policy = RetryPolicy(sleep=lambda _: None)
    with pytest.raises(ProviderError):
        policy.run(operation)
    assert calls == 1


def test_retry_after_is_honored_within_maximum():
    delays = []
    outcomes = [ProviderError("rate limited", transient=True, retry_after=5), "ok"]

    def operation():
        outcome = outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    policy = RetryPolicy(max_delay=4, sleep=delays.append, jitter=lambda: 0.5)
    assert policy.run(operation) == "ok"
    assert delays == [4]
