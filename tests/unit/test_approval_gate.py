import json

from ai_agent.core.tool_models import ToolCall
from ai_agent.security import ApprovalGate, ApprovalRequest
from ai_agent.tools import ToolDefinition, ToolRegistry


def _protected_registry(handler, gate=None):
    return ToolRegistry(
        [
            ToolDefinition(
                "write_project_file",
                "Create or replace a project file.",
                {
                    "type": "object",
                    "properties": {
                        "path": {"type": "string"},
                        "content": {"type": "string"},
                    },
                    "required": ["path", "content"],
                },
                handler,
                requires_approval=True,
            )
        ],
        approval_gate=gate,
    )


def test_approval_request_contains_exact_tool_and_canonical_arguments():
    requests = []
    gate = ApprovalGate(requests.append)
    call = ToolCall(
        "call-1",
        "write_project_file",
        {"content": "print('ok')", "path": "src/app.py"},
    )

    assert gate.request(call, call.arguments) is False
    request = requests[0]

    assert isinstance(request, ApprovalRequest)
    assert request.call_id == "call-1"
    assert request.tool_name == "write_project_file"
    assert json.loads(request.arguments_json) == {
        "content": "print('ok')",
        "path": "src/app.py",
    }
    assert request.arguments_json == (
        '{"content":"print(\'ok\')","path":"src/app.py"}'
    )


def test_protected_tool_is_denied_when_no_approval_gate_is_configured():
    executed = []
    registry = _protected_registry(lambda **kwargs: executed.append(kwargs) or "saved")

    result = registry.execute(
        ToolCall("call-1", "write_project_file", {"path": "app.py", "content": "x"})
    )

    assert result.is_error is True
    assert "approval gate" in result.content
    assert executed == []


def test_protected_tool_executes_only_after_positive_approval():
    requests = []
    executed = []
    gate = ApprovalGate(lambda request: requests.append(request) or True)
    registry = _protected_registry(
        lambda **kwargs: executed.append(kwargs) or "saved",
        gate,
    )
    call = ToolCall(
        "call-1",
        "write_project_file",
        {"path": "app.py", "content": "print('ok')"},
    )

    result = registry.execute(call)

    assert result.is_error is False
    assert result.content == "saved"
    assert len(requests) == 1
    assert executed == [{"path": "app.py", "content": "print('ok')"}]


def test_denial_prevents_protected_handler_execution():
    executed = []
    registry = _protected_registry(
        lambda **kwargs: executed.append(kwargs) or "saved",
        ApprovalGate(lambda request: False),
    )

    result = registry.execute(
        ToolCall("call-1", "write_project_file", {"path": "app.py", "content": "x"})
    )

    assert result.is_error is True
    assert "not approved" in result.content
    assert executed == []


def test_approval_is_requested_again_for_each_tool_call():
    requests = []
    registry = _protected_registry(
        lambda **kwargs: "saved",
        ApprovalGate(lambda request: requests.append(request) or True),
    )

    for call_id in ("call-1", "call-2"):
        result = registry.execute(
            ToolCall(call_id, "write_project_file", {"path": "app.py", "content": "x"})
        )
        assert result.is_error is False

    assert len(requests) == 2
    assert requests[0].request_id != requests[1].request_id


def test_invalid_arguments_are_rejected_before_approval_is_requested():
    requests = []
    registry = _protected_registry(
        lambda **kwargs: "saved",
        ApprovalGate(lambda request: requests.append(request) or True),
    )

    result = registry.execute(
        ToolCall("call-1", "write_project_file", {"path": "app.py", "unexpected": "x"})
    )

    assert result.is_error is True
    assert requests == []
