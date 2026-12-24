from types import SimpleNamespace

import pytest

from ai_agent.core.errors import ProviderError
from ai_agent.core.models import Message
from ai_agent.providers.gemini import GeminiProvider


def make_provider(response=None, error=None):
    provider = GeminiProvider.__new__(GeminiProvider)
    provider.model = "test-model"

    def generate_content(**_kwargs):
        if error is not None:
            raise error
        return response

    provider.client = SimpleNamespace(
        models=SimpleNamespace(generate_content=generate_content)
    )
    return provider


def test_generate_returns_non_empty_text():
    provider = make_provider(response=SimpleNamespace(text="Hello"))

    result = provider.generate(
        [Message("user", "Hi")],
        system_instruction="system",
        temperature=0.2,
    )

    assert result == "Hello"


def test_empty_response_is_a_permanent_provider_error():
    provider = make_provider(response=SimpleNamespace(text=None))

    with pytest.raises(ProviderError, match="empty response") as captured:
        provider.generate(
            [Message("user", "Hi")],
            system_instruction="system",
            temperature=0.2,
        )

    assert captured.value.transient is False


def test_daily_quota_exhaustion_is_not_retried():
    error = RuntimeError(
        "429 RESOURCE_EXHAUSTED: Generate content requests per day limit exceeded"
    )
    provider = make_provider(error=error)

    with pytest.raises(ProviderError) as captured:
        provider.generate(
            [Message("user", "Hi")],
            system_instruction="system",
            temperature=0.2,
        )

    assert captured.value.transient is False


def test_network_timeout_is_transient():
    error = type("ReadTimeout", (Exception,), {})("read timed out")
    provider = make_provider(error=error)

    with pytest.raises(ProviderError) as captured:
        provider.generate(
            [Message("user", "Hi")],
            system_instruction="system",
            temperature=0.2,
        )

    assert captured.value.transient is True


def test_retry_after_is_read_from_google_retry_info():
    error = RuntimeError("quota temporarily exhausted")
    error.details = [{"retryDelay": "12.5s"}]

    assert GeminiProvider._retry_after(error) == 12.5
