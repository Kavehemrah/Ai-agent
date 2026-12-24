from ai_agent.core.tool_models import ToolCall
from ai_agent.gui.worker import ApprovalPrompt
from ai_agent.security import ApprovalRequest


def _request():
    return ApprovalRequest(
        request_id="request-1",
        call_id="call-1",
        tool_name="write_project_file",
        arguments_json='{"content":"new","path":"src/app.py"}',
    )


def test_approval_prompt_returns_positive_decision_once():
    prompt = ApprovalPrompt(_request())

    assert prompt.resolve(True) is True
    assert prompt.wait() is True
    assert prompt.resolve(False) is False
    assert prompt.wait() is True


def test_approval_prompt_rejects_denial():
    prompt = ApprovalPrompt(_request())

    assert prompt.resolve(False) is True
    assert prompt.wait() is False


def test_approval_prompt_fails_closed_when_timed_out():
    prompt = ApprovalPrompt(_request(), timeout_seconds=0.01)

    assert prompt.wait() is False
    assert prompt.resolve(True) is True
    assert prompt.wait() is True


def test_approval_prompt_rejects_non_boolean_decision():
    prompt = ApprovalPrompt(_request())

    assert prompt.resolve(1) is False
    assert prompt.wait() is False
