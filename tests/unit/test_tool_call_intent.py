from types import SimpleNamespace

import pytest

from ai_agent.core.conversation import ConversationService, _requires_tool_call
from ai_agent.core.errors import AgentError
from ai_agent.core.models import Message
from ai_agent.core.tool_models import (
    REQUIRE_TOOL_CALL_MARKER,
    ModelTurn,
    ToolCall,
)
from ai_agent.providers.gemini import GeminiProvider
from ai_agent.tools import ToolDefinition, ToolRegistry


class FakeToolProvider:
    def __init__(self, turns):
        self.turns = list(turns)
        self.system_instructions = []

    def generate(self, *_args, **_kwargs):
        raise AssertionError("Tool-enabled requests must use generate_turn.")

    def generate_turn(
        self,
        messages,
        *,
        system_instruction,
        temperature,
        tool_declarations,
        tool_trace,
    ):
        self.system_instructions.append(system_instruction)
        return self.turns.pop(0)


def make_registry():
    return ToolRegistry([
        ToolDefinition(
            "read",
            "Read a file",
            {
                "type": "object",
                "properties": {"path": {"type": "string"}},
                "required": ["path"],
            },
            lambda path: f"contents of {path}",
        ),
        ToolDefinition(
            "edit_project_file",
            "Edit a file",
            {
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "original_content": {"type": "string"},
                    "content": {"type": "string"},
                },
                "required": ["path", "original_content", "content"],
            },
            lambda path, original_content, content: "updated",
        ),
    ])


@pytest.mark.parametrize(
    "question",
    [
        "تغییرات را اعمال کن",
        "لطفاً فایل را اصلاح کن",
        "این فایل را ویرایش کن",
        "Apply the changes",
        "Please edit the file",
    ],
)
def test_explicit_file_commands_require_tool_call(question):
    assert _requires_tool_call(question) is True


@pytest.mark.parametrize(
    "question",
    [
        "فایل را بررسی کن",
        "توضیح بده چطور تغییرات را اعمال کنم",
        "توضیح بده چگونه فایل را ویرایش کنم",
        "چطور فایل را ذخیره کنم؟",
        "چگونه فایل را ویرایش کنم؟",
        "به چه صورت تغییرات را اعمال کنم؟",
        "سلام، حالت چطور است؟",
    ],
)
def test_non_mutating_requests_do_not_require_tool_call(question):
    assert _requires_tool_call(question) is False


def test_required_tool_request_fails_closed_when_model_returns_only_text():
    provider = FakeToolProvider([ModelTurn(text="کد را مستقیم جایگزین کنید.")])
    service = ConversationService(
        provider,
        system_instruction="system",
        tool_registry=make_registry(),
    )

    with pytest.raises(AgentError, match="هیچ تغییری در فایل انجام نشد"):
        service.ask("تغییرات را اعمال کن")

    assert REQUIRE_TOOL_CALL_MARKER in provider.system_instructions[0]
    assert service.history == ()


def test_required_tool_request_executes_tool_before_final_answer():
    provider = FakeToolProvider([
        ModelTurn(tool_calls=(ToolCall("read-1", "read", {"path": "a.py"}),)),
        ModelTurn(tool_calls=(ToolCall(
            "edit-1",
            "edit_project_file",
            {
                "path": "a.py",
                "original_content": "old",
                "content": "new",
            },
        ),)),
        ModelTurn(text="فایل با موفقیت ویرایش شد."),
    ])
    service = ConversationService(
        provider,
        system_instruction="system",
        tool_registry=make_registry(),
    )

    assert service.ask("فایل را اصلاح کن") == "فایل با موفقیت ویرایش شد."
    assert REQUIRE_TOOL_CALL_MARKER in provider.system_instructions[0]
    assert REQUIRE_TOOL_CALL_MARKER in provider.system_instructions[1]
    assert REQUIRE_TOOL_CALL_MARKER not in provider.system_instructions[2]


def test_gemini_uses_any_mode_only_when_tool_call_is_required():
    captured = {}
    provider = GeminiProvider.__new__(GeminiProvider)
    provider.model = "test-model"

    def generate_content(**kwargs):
        captured.update(kwargs)
        return SimpleNamespace(text="tool response")

    provider.client = SimpleNamespace(
        models=SimpleNamespace(generate_content=generate_content)
    )

    provider.generate_turn(
        [Message("user", "تغییرات را اعمال کن")],
        system_instruction=f"system\\n{REQUIRE_TOOL_CALL_MARKER}",
        temperature=0.2,
        tool_declarations=[
            {
                "name": "read",
                "description": "Read a file",
                "parameters": {"type": "object", "properties": {}},
            }
        ],
        tool_trace=(),
    )

    config = captured["config"]
    assert config["tool_config"]["function_calling_config"]["mode"] == "ANY"
    assert REQUIRE_TOOL_CALL_MARKER not in config["system_instruction"]
