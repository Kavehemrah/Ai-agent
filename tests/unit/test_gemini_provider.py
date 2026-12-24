from types import SimpleNamespace

import pytest

from ai_agent.core.errors import ProviderError
from ai_agent.core.models import Message
from ai_agent.core.tool_models import ToolCall, ToolResult, ToolTrace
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
    error = type("ReadTimeout", (Exception,), {} )("read timed out")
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


def test_generate_turn_preserves_original_content_and_thought_signature():
    function_call = SimpleNamespace(
        id="call-1", name="read_project_file", args={"path": "app.py"}
    )
    original_content = SimpleNamespace(
        role="model",
        parts=[
            SimpleNamespace(
                text=None,
                function_call=function_call,
                thought_signature="opaque-signature-value",
            )
        ],
    )
    response = SimpleNamespace(
        candidates=[SimpleNamespace(content=original_content)],
        text=None,
    )
    provider = make_provider(response=response)

    turn = provider.generate_turn(
        [Message("user", "read app.py")],
        system_instruction="system",
        temperature=0.2,
        tool_declarations=[{
            "name": "read_project_file",
            "description": "Read a project file",
            "parameters": {
                "type": "object",
                "properties": {"path": {"type": "string"}},
            },
        }],
        tool_trace=(),
    )

    assert turn.text == ""
    assert len(turn.tool_calls) == 1
    assert turn.tool_calls[0].id == "call-1"
    assert turn.tool_calls[0].arguments == {"path": "app.py"}
    assert turn.provider_state is original_content
    assert (
        turn.provider_state.parts[0].thought_signature
        == "opaque-signature-value"
    )


def test_tool_trace_reuses_original_model_content_and_returns_tool_result():
    captured = {}
    provider = make_provider(response=SimpleNamespace(text="Done"))

    def generate_content(**kwargs):
        captured.update(kwargs)
        return SimpleNamespace(text="Done")

    provider.client.models.generate_content = generate_content
    original_content = SimpleNamespace(
        role="model",
        parts=[
            SimpleNamespace(
                function_call=SimpleNamespace(
                    id="call-1",
                    name="read_project_file",
                    args={"path": "app.py"},
                ),
                thought_signature="opaque-signature-value",
            )
        ],
    )
    trace = ToolTrace(
        ToolCall("call-1", "read_project_file", {"path": "app.py"}),
        ToolResult("call-1", "read_project_file", "print('ok')"),
        original_content,
    )

    provider.generate_turn(
        [Message("user", "inspect")],
        system_instruction="system",
        temperature=0.2,
        tool_declarations=[],
        tool_trace=[trace],
    )

    contents = captured["contents"]
    assert contents[-2] is original_content
    assert (
        contents[-1]["parts"][0]["function_response"]["response"]["content"]
        == "print('ok')"
    )
