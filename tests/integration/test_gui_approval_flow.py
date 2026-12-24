"""End-to-end GUI approval bridge tests using a harmless in-memory tool."""

from __future__ import annotations

import os
import time
from typing import Any

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QMessageBox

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

        original_exec = QMessageBox.exec

        def automated_dialog(dialog):
            assert dialog.windowTitle() == "تأیید عملیات"
            assert "safe_approval_probe" in dialog.informativeText()
            assert "This operation changes nothing." in dialog.detailedText()

            def choose_button():
                button = (
                    QMessageBox.StandardButton.Yes
                    if approved
                    else QMessageBox.StandardButton.No
                )
                dialog.button(button).click()

            QTimer.singleShot(0, choose_button)
            return original_exec(dialog)

        monkeypatch.setattr(QMessageBox, "exec", automated_dialog)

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
        monkeypatch.setattr(QMessageBox, "exec", original_exec)
