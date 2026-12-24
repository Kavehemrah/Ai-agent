from ai_agent.core.conversation import ConversationService
from ai_agent.core.errors import ConversationCancelled, ProviderError
from ai_agent.core.models import Message
from ai_agent.core.retry import RetryPolicy


class FakeProvider:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def generate(self, messages, *, system_instruction, temperature):
        self.calls.append((list(messages), system_instruction, temperature))
        result = self.responses.pop(0)
        if isinstance(result, Exception):
            raise result
        return result


def test_conversation_preserves_context_between_turns():
    provider = FakeProvider(["سلام", "ادامه پاسخ"])
    service = ConversationService(provider, system_instruction="system")

    assert service.ask("سلام") == "سلام"
    assert service.ask("ادامه بده") == "ادامه پاسخ"

    second_request = provider.calls[1][0]
    assert second_request == [
        Message("user", "سلام"),
        Message("assistant", "سلام"),
        Message("user", "ادامه بده"),
    ]


def test_failed_request_does_not_pollute_history():
    provider = FakeProvider([ProviderError("offline")])
    service = ConversationService(provider, system_instruction="system")

    try:
        service.ask("question")
    except ProviderError:
        pass

    assert service.history == ()


def test_history_is_bounded():
    provider = FakeProvider(["a1", "a2", "a3"])
    service = ConversationService(
        provider, system_instruction="system", max_history_messages=4
    )
    for question in ("q1", "q2", "q3"):
        service.ask(question)
    assert len(service.history) == 4
    assert service.history[0].content == "q2"


def test_cancelled_conversation_does_not_call_provider():
    from threading import Event

    event = Event()
    event.set()
    provider = FakeProvider(["unused"])
    service = ConversationService(
        provider, system_instruction="system", cancellation_event=event
    )

    try:
        service.ask("question")
    except ConversationCancelled:
        pass

    assert provider.calls == []


def test_empty_message_is_rejected():
    import pytest

    with pytest.raises(ValueError):
        Message("user", "  ")
