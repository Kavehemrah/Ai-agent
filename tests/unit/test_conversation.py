import pytest

from ai_agent.core.conversation import ConversationService
from ai_agent.core.errors import AgentError, ConversationCancelled, ProviderError
from ai_agent.core.models import Message
from ai_agent.core.tool_models import ModelTurn, ToolCall
from ai_agent.tools import ToolDefinition, ToolRegistry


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
    with pytest.raises(ValueError):
        Message("user", "  ")


def test_initial_history_is_used_for_the_next_request():
    history = [Message("user", "قبلی"), Message("assistant", "پاسخ قبلی")]
    provider = FakeProvider(["پاسخ جدید"])
    service = ConversationService(
        provider, system_instruction="system", initial_history=history
    )

    service.ask("ادامه")

    assert provider.calls[0][0] == [*history, Message("user", "ادامه")]


def test_turn_is_persisted_only_after_a_successful_response():
    saved_turns = []
    provider = FakeProvider([ProviderError("offline"), "پاسخ موفق"])
    service = ConversationService(
        provider,
        system_instruction="system",
        persist_turn=lambda user, assistant: saved_turns.append((user, assistant)),
    )

    try:
        service.ask("پرسش")
    except ProviderError:
        pass

    assert saved_turns == []
    assert service.ask("پرسش") == "پاسخ موفق"
    assert saved_turns == [
        (Message("user", "پرسش"), Message("assistant", "پاسخ موفق"))
    ]


class FakeToolProvider:
    def __init__(self, turns):
        self.turns = list(turns)
        self.calls = []

    def generate(self, messages, *, system_instruction, temperature):
        raise AssertionError("Tool-enabled requests must use generate_turn.")

    def generate_turn(
        self, messages, *, system_instruction, temperature,
        tool_declarations, tool_trace
    ):
        self.calls.append((list(messages), list(tool_declarations), list(tool_trace)))
        return self.turns.pop(0)


def test_agent_executes_tool_then_returns_final_answer_and_persists_once():
    provider = FakeToolProvider([
        ModelTurn(tool_calls=(ToolCall("call-1", "read", {"path": "app.py"}),)),
        ModelTurn(text="فایل برنامه یک اسکریپت پایتون است."),
    ])
    saved = []
    registry = ToolRegistry([
        ToolDefinition(
            "read", "Read project file",
            {"type": "object", "properties": {"path": {"type": "string"}},
             "required": ["path"]},
            lambda path: f"content of {path}",
        )
    ])
    service = ConversationService(
        provider, system_instruction="system", tool_registry=registry,
        persist_turn=lambda user, assistant: saved.append((user, assistant)),
    )

    answer = service.ask("فایل app.py را بررسی کن")

    assert answer == "فایل برنامه یک اسکریپت پایتون است."
    assert provider.calls[1][2][0].result.content == "content of app.py"
    assert saved == [
        (Message("user", "فایل app.py را بررسی کن"),
         Message("assistant", "فایل برنامه یک اسکریپت پایتون است."))
    ]
    assert service.history == saved[0]


def test_agent_rejects_tool_loop_when_round_budget_is_exhausted():
    provider = FakeToolProvider([
        ModelTurn(tool_calls=(ToolCall("1", "read", {"path": "a.py"}),)),
        ModelTurn(tool_calls=(ToolCall("2", "read", {"path": "b.py"}),)),
    ])
    registry = ToolRegistry([
        ToolDefinition(
            "read", "Read",
            {"type": "object", "properties": {"path": {"type": "string"}},
             "required": ["path"]},
            lambda path: path,
        )
    ])
    service = ConversationService(
        provider, system_instruction="system", tool_registry=registry,
        max_tool_rounds=2,
    )

    with pytest.raises(AgentError, match="مراحل استفاده از ابزار"):
        service.ask("inspect")
    assert service.history == ()


def test_tool_activity_callback_receives_completed_tool_result():
    from ai_agent.core.tool_models import ToolTrace

    events = []
    provider = FakeToolProvider([
        ModelTurn(tool_calls=(ToolCall("call-activity", "read", {"path": "app.py"}),)),
        ModelTurn(text="تحلیل تمام شد."),
    ])
    registry = ToolRegistry([
        ToolDefinition(
            "read", "Read project file",
            {
                "type": "object",
                "properties": {"path": {"type": "string"}},
                "required": ["path"],
            },
            lambda path: f"contents: {path}",
        )
    ])
    service = ConversationService(
        provider,
        system_instruction="system",
        tool_registry=registry,
        tool_event_callback=events.append,
    )

    assert service.ask("app.py را بخوان") == "تحلیل تمام شد."
    assert len(events) == 1
    assert isinstance(events[0], ToolTrace)
    assert events[0].call.name == "read"
    assert events[0].result.content == "contents: app.py"
