from ai_agent.core.tool_models import ToolCall
from ai_agent.project import ProjectWorkspace
from ai_agent.security.approvals import ApprovalGate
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


def test_workspace_registry_exposes_read_and_approval_gated_write_tools(tmp_path):
    (tmp_path / "app.py").write_text("print('hello')", encoding="utf-8")
    registry = create_workspace_registry(ProjectWorkspace(tmp_path))

    names = {item["name"] for item in registry.provider_declarations()}
    read_result = registry.execute(
        ToolCall("1", "read_project_file", {"path": "app.py"})
    )
    denied = registry.execute(
        ToolCall(
            "2",
            "write_project_file",
            {"path": "app.py", "content": "print('updated')"},
        )
    )

    assert names == {
        "inspect_project_metadata",
        "list_project_files",
        "read_project_file",
        "search_project_text",
        "edit_project_file",
        "write_project_file",
    }
    assert "print('hello')" in read_result.content
    assert "[PYAGENT_SNAPSHOT_ID:" in read_result.content
    assert denied.is_error is True
    assert "no approval gate" in denied.content
    assert (tmp_path / "app.py").read_text(encoding="utf-8") == "print('hello')"


def test_workspace_write_requires_approval_for_exact_path_and_content(tmp_path):
    target = tmp_path / "app.py"
    target.write_text("print('before')", encoding="utf-8")
    approved_requests = []

    def approve(request):
        approved_requests.append(request)
        return True

    registry = create_workspace_registry(
        ProjectWorkspace(tmp_path),
        approval_gate=ApprovalGate(approve),
    )
    proposed_content = "print('after')"
    result = registry.execute(
        ToolCall(
            "write-1",
            "write_project_file",
            {"path": "app.py", "content": proposed_content},
        )
    )

    assert result.is_error is False
    assert target.read_text(encoding="utf-8") == proposed_content
    assert len(approved_requests) == 1
    assert approved_requests[0].tool_name == "write_project_file"
    assert '"path":"app.py"' in approved_requests[0].arguments_json
    assert proposed_content in approved_requests[0].arguments_json


def test_workspace_write_denial_leaves_existing_file_unchanged(tmp_path):
    target = tmp_path / "app.py"
    original = "print('original')"
    target.write_text(original, encoding="utf-8")
    registry = create_workspace_registry(
        ProjectWorkspace(tmp_path),
        approval_gate=ApprovalGate(lambda request: False),
    )

    result = registry.execute(
        ToolCall(
            "write-denied",
            "write_project_file",
            {"path": "app.py", "content": "print('not-approved')"},
        )
    )

    assert result.is_error is True
    assert "not approved" in result.content
    assert target.read_text(encoding="utf-8") == original



def test_workspace_edit_requires_approval_and_applies_exact_snapshot(tmp_path):
    target = tmp_path / "app.py"
    original = "print('before')"
    target.write_text(original, encoding="utf-8")
    workspace = ProjectWorkspace(tmp_path)
    _, snapshot_id = workspace.read_snapshot("app.py")
    approved_requests = []
    registry = create_workspace_registry(
        workspace,
        approval_gate=ApprovalGate(lambda request: approved_requests.append(request) or True),
    )

    result = registry.execute(
        ToolCall(
            "edit-1",
            "edit_project_file",
            {
                "path": "app.py",
                "snapshot_id": snapshot_id,
                "content": "print('after')",
            },
        )
    )

    assert result.is_error is False
    assert target.read_text(encoding="utf-8") == "print('after')"
    assert len(approved_requests) == 1
    assert approved_requests[0].tool_name == "edit_project_file"


def test_workspace_edit_denial_leaves_file_unchanged(tmp_path):
    target = tmp_path / "app.py"
    original = "print('before')"
    target.write_text(original, encoding="utf-8")
    workspace = ProjectWorkspace(tmp_path)
    _, snapshot_id = workspace.read_snapshot("app.py")
    registry = create_workspace_registry(
        workspace,
        approval_gate=ApprovalGate(lambda request: False),
    )

    result = registry.execute(
        ToolCall(
            "edit-denied",
            "edit_project_file",
            {"path": "app.py", "snapshot_id": snapshot_id, "content": "print('after')"},
        )
    )

    assert result.is_error is True
    assert target.read_text(encoding="utf-8") == original


def test_workspace_metadata_tool_returns_static_project_summary(tmp_path):
    (tmp_path / "main.py").write_text("print('hello')", encoding="utf-8")
    registry = create_workspace_registry(ProjectWorkspace(tmp_path))

    result = registry.execute(ToolCall("metadata-1", "inspect_project_metadata", {}))

    assert result.is_error is False
    assert "زبان‌های شناسایی‌شده: Python" in result.content
    assert "نقاط ورود احتمالی: main.py" in result.content
