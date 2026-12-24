from ai_agent.core.tool_models import ToolCall
from ai_agent.project import ProjectWorkspace
from ai_agent.tools import ToolDefinition, ToolRegistry, create_workspace_registry


def test_registry_executes_only_registered_tool():
    registry = ToolRegistry([
        ToolDefinition(
            "echo", "Echo text",
            {"type": "object", "properties": {"text": {"type": "string"}},
             "required": ["text"]},
            lambda text: text,
        )
    ])

    result = registry.execute(ToolCall("1", "echo", {"text": "hello"}))

    assert result.content == "hello"
    assert result.is_error is False


def test_unknown_tool_is_rejected():
    registry = ToolRegistry([])

    result = registry.execute(ToolCall("1", "shell", {}))

    assert result.is_error is True
    assert "not available" in result.content


def test_unknown_and_missing_arguments_are_rejected():
    registry = ToolRegistry([
        ToolDefinition(
            "read", "Read file",
            {"type": "object", "properties": {"path": {"type": "string"}},
             "required": ["path"]},
            lambda path: path,
        )
    ])

    unknown = registry.execute(ToolCall("1", "read", {"path": "a.py", "extra": True}))
    missing = registry.execute(ToolCall("2", "read", {}))

    assert unknown.is_error is True
    assert missing.is_error is True


def test_registry_enforces_argument_types_and_result_budget():
    registry = ToolRegistry([
        ToolDefinition(
            "echo", "Echo text",
            {"type": "object", "properties": {"text": {"type": "string"}},
             "required": ["text"]},
            lambda text: text,
        )
    ], max_result_chars=32)

    wrong_type = registry.execute(ToolCall("1", "echo", {"text": 42}))
    long_text = "abcdefghijklmnopqrstuvwxyz0123456789"
    truncated = registry.execute(ToolCall("2", "echo", {"text": long_text}))

    assert wrong_type.is_error is True
    assert truncated.content.endswith("[نتیجه کوتاه شد]")
    assert len(truncated.content) <= 32


def test_workspace_registry_exposes_only_read_operations(tmp_path):
    (tmp_path / "app.py").write_text("print('hello')", encoding="utf-8")
    registry = create_workspace_registry(ProjectWorkspace(tmp_path))

    names = {item["name"] for item in registry.provider_declarations()}
    read_result = registry.execute(
        ToolCall("1", "read_project_file", {"path": "app.py"})
    )

    assert names == {
        "list_project_files", "read_project_file", "search_project_text"
    }
    assert read_result.content == "print('hello')"
