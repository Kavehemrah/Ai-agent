"""End-to-end GUI approval bridge tests using a harmless in-memory tool."""

from __future__ import annotations

import os
import time
from typing import Any

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QDialogButtonBox,
    QLabel,
    QTextEdit,
)

from ai_agent.core.tool_models import ModelTurn, ToolCall
from ai_agent.gui import window as window_module
from ai_agent.gui.window import MainWindow
from ai_agent.project import ProjectWorkspace
from ai_agent.storage.sessions import SQLiteSessionRepository
from ai_agent.tools.registry import ToolDefinition, ToolRegistry


class _FakeProvider:
    def __init__(self) -> None:
        self.turn = 0

    def generate(self, *args: Any, **kwargs: Any) -> str:
        raise AssertionError("The tool-capable provider method should be used.")

    def generate_turn(self, *args: Any, **kwargs: Any) -> ModelTurn:
        self.turn += 1
        if self.turn == 1:
            return ModelTurn(
                tool_calls=(
                    ToolCall(
                        id="approval-demo-call",
                        name="safe_approval_probe",
                        arguments={"message": "This operation changes nothing."},
                    ),
                )
            )
        return ModelTurn(text="Approval flow test completed.")


def test_gui_approval_bridge_allows_and_denies_safe_tool(
    tmp_path, monkeypatch
):
    app = QApplication.instance() or QApplication([])
    decisions = (True, False)

    for approved in decisions:
        called: list[str] = []
        provider = _FakeProvider()

        def safe_probe(message: str) -> str:
            called.append(message)
            return "No files were changed."

        registry = ToolRegistry(
            [
                ToolDefinition(
                    name="safe_approval_probe",
                    description="A harmless in-memory approval test.",
                    parameters={
                        "type": "object",
                        "properties": {"message": {"type": "string"}},
                        "required": ["message"],
                    },
                    handler=safe_probe,
                    requires_approval=True,
                )
            ]
        )
        def build_test_registry(*args, **kwargs):
            registry.approval_gate = kwargs["approval_gate"]
            return registry

        monkeypatch.setattr(
            window_module,
            "create_workspace_registry",
            build_test_registry,
        )

        original_exec = QDialog.exec

        def automated_dialog(dialog):
            assert dialog.windowTitle() == "تأیید عملیات"
            details = dialog.findChild(QTextEdit, "approvalDetails")
            assert details is not None
            displayed = details.toPlainText()
            heading_text = " ".join(
                label.text() for label in dialog.findChildren(QLabel)
            )
            assert "safe_approval_probe" in heading_text
            assert "This operation changes nothing." in displayed
            buttons = dialog.findChild(QDialogButtonBox)
            assert buttons is not None
            assert buttons.button(QDialogButtonBox.StandardButton.No).isDefault()

            def choose_button():
                button = (
                    QDialogButtonBox.StandardButton.Yes
                    if approved
                    else QDialogButtonBox.StandardButton.No
                )
                buttons.button(button).click()

            QTimer.singleShot(0, choose_button)
            return original_exec(dialog)

        monkeypatch.setattr(QDialog, "exec", automated_dialog)

        repository = SQLiteSessionRepository(tmp_path / f"session-{approved}.sqlite3")
        window = MainWindow(
            provider,
            repository,
            system_instruction="Test",
            model_name="fake",
        )
        window.workspace = ProjectWorkspace(tmp_path)
        window.input.setPlainText("Run the harmless approval probe.")
        window._send_message()

        deadline = time.monotonic() + 10
        while window.worker is not None and window.worker.isRunning():
            app.processEvents()
            if time.monotonic() > deadline:
                raise TimeoutError("GUI approval flow did not finish.")
            time.sleep(0.005)
        app.processEvents()

        assert called == (
            ["This operation changes nothing."] if approved else []
        )
        assert window.service is not None
        assert window.service.history[-1].content == "Approval flow test completed."
        window.close()
        monkeypatch.setattr(QDialog, "exec", original_exec)



class _FakeWriteProvider:
    def __init__(self, path: str, proposed_content: str) -> None:
        self.turn = 0
        self.path = path
        self.proposed_content = proposed_content

    def generate(self, *args: Any, **kwargs: Any) -> str:
        raise AssertionError("The tool-capable provider method should be used.")

    def generate_turn(self, *args: Any, **kwargs: Any) -> ModelTurn:
        self.turn += 1
        if self.turn == 1:
            return ModelTurn(
                tool_calls=(
                    ToolCall(
                        id="write-file-approval-call",
                        name="write_project_file",
                        arguments={
                            "path": self.path,
                            "content": self.proposed_content,
                        },
                    ),
                )
            )
        return ModelTurn(text="File write approval flow completed.")


@pytest.mark.parametrize("approved", [True, False])
def test_gui_file_write_requires_visible_exact_approval(
    tmp_path, monkeypatch, approved
):
    app = QApplication.instance() or QApplication([])
    target = tmp_path / "module.py"
    original_content = "print('original')"
    target.write_text(original_content, encoding="utf-8")
    proposed_content = (
        "def generated_value():\n"
        "    return '" + ("approved-content-" * 80) + "'\n"
    )
    provider = _FakeWriteProvider("module.py", proposed_content)
    repository = SQLiteSessionRepository(
        tmp_path / f"write-session-{approved}.sqlite3"
    )
    window = MainWindow(
        provider,
        repository,
        system_instruction="Test",
        model_name="fake",
    )
    window.workspace = ProjectWorkspace(tmp_path)
    window.input.setPlainText("Create or update module.py.")
    original_exec = QDialog.exec

    def automated_dialog(dialog):
        assert dialog.windowTitle() == "تأیید عملیات"
        details = dialog.findChild(QTextEdit, "approvalDetails")
        assert details is not None
        displayed = details.toPlainText()
        assert "مسیر فایل: module.py" in displayed
        assert proposed_content in displayed
        buttons = dialog.findChild(QDialogButtonBox)
        assert buttons is not None
        assert buttons.button(QDialogButtonBox.StandardButton.No).isDefault()

        def choose_button():
            button = (
                QDialogButtonBox.StandardButton.Yes
                if approved
                else QDialogButtonBox.StandardButton.No
            )
            buttons.button(button).click()

        QTimer.singleShot(0, choose_button)
        return original_exec(dialog)

    monkeypatch.setattr(QDialog, "exec", automated_dialog)
    window._send_message()

    deadline = time.monotonic() + 10
    while window.worker is not None and window.worker.isRunning():
        app.processEvents()
        if time.monotonic() > deadline:
            raise TimeoutError("GUI file-write approval flow did not finish.")
        time.sleep(0.005)
    app.processEvents()

    expected_content = proposed_content if approved else original_content
    assert target.read_text(encoding="utf-8") == expected_content
    assert window.service is not None
    assert window.service.history[-1].content == "File write approval flow completed."
    window.close()



class _FakeEditProvider:
    def __init__(self, path: str, snapshot_id: str, proposed: str) -> None:
        self.turn = 0
        self.path = path
        self.snapshot_id = snapshot_id
        self.proposed = proposed

    def generate(self, *args: Any, **kwargs: Any) -> str:
        raise AssertionError("The tool-capable provider method should be used.")

    def generate_turn(self, *args: Any, **kwargs: Any) -> ModelTurn:
        self.turn += 1
        if self.turn == 1:
            return ModelTurn(
                tool_calls=(
                    ToolCall(
                        id="edit-file-approval-call",
                        name="edit_project_file",
                        arguments={
                            "path": self.path,
                            "snapshot_id": self.snapshot_id,
                            "content": self.proposed,
                        },
                    ),
                )
            )
        return ModelTurn(text="File edit approval flow completed.")


@pytest.mark.parametrize("approved", [True, False])
def test_gui_file_edit_shows_unified_diff_and_requires_approval(
    tmp_path, monkeypatch, approved
):
    app = QApplication.instance() or QApplication([])
    target = tmp_path / "module.py"
    original = "def value():\n    return 1\n"
    proposed = "def value():\n    return 2\n"
    target.write_text(original, encoding="utf-8")
    workspace = ProjectWorkspace(tmp_path)
    _, snapshot_id = workspace.read_snapshot("module.py")
    provider = _FakeEditProvider("module.py", snapshot_id, proposed)
    repository = SQLiteSessionRepository(
        tmp_path / f"edit-session-{approved}.sqlite3"
    )
    window = MainWindow(
        provider,
        repository,
        system_instruction="Test",
        model_name="fake",
    )
    window.workspace = workspace
    window.input.setPlainText("Edit module.py.")
    original_exec = QDialog.exec

    def automated_dialog(dialog):
        assert dialog.windowTitle() == "تأیید عملیات"
        details = dialog.findChild(QTextEdit, "approvalDetails")
        assert details is not None
        displayed = details.toPlainText()
        assert "مسیر فایل: module.py" in displayed
        assert "--- a/module.py" in displayed
        assert "+++ b/module.py" in displayed
        assert "-    return 1" in displayed
        assert "+    return 2" in displayed
        buttons = dialog.findChild(QDialogButtonBox)
        assert buttons is not None
        assert buttons.button(QDialogButtonBox.StandardButton.No).isDefault()

        def choose_button():
            button = (
                QDialogButtonBox.StandardButton.Yes
                if approved
                else QDialogButtonBox.StandardButton.No
            )
            buttons.button(button).click()

        QTimer.singleShot(0, choose_button)
        return original_exec(dialog)

    monkeypatch.setattr(QDialog, "exec", automated_dialog)
    window._send_message()

    deadline = time.monotonic() + 10
    while window.worker is not None and window.worker.isRunning():
        app.processEvents()
        if time.monotonic() > deadline:
            raise TimeoutError("GUI file-edit approval flow did not finish.")
        time.sleep(0.005)
    app.processEvents()

    expected = proposed if approved else original
    assert target.read_text(encoding="utf-8") == expected
    backups = list((tmp_path / ".pyagent-backups").glob("module.py.*.bak"))
    if approved:
        assert len(backups) == 1
        assert backups[0].read_text(encoding="utf-8") == original
    else:
        assert backups == []
    assert window.service is not None
    assert window.service.history[-1].content == "File edit approval flow completed."
    window.close()
