"""Background worker for non-blocking model requests and approval prompts."""

from __future__ import annotations

from collections.abc import Callable
from threading import Event, Lock

from PySide6.QtCore import QThread, Signal

from ai_agent.core.conversation import ConversationService
from ai_agent.core.tool_models import ToolTrace
from ai_agent.security.approvals import ApprovalRequest


class ApprovalPrompt:
    """Thread-safe, one-shot response channel for a GUI approval dialog."""

    def __init__(
        self, request: ApprovalRequest, *, timeout_seconds: float = 180.0
    ) -> None:
        if timeout_seconds <= 0:
            raise ValueError("Approval timeout must be positive.")
        self.request = request
        self.timeout_seconds = timeout_seconds
        self._event = Event()
        self._lock = Lock()
        self._approved = False

    def resolve(self, approved: bool) -> bool:
        """Resolve this prompt once; later or non-boolean decisions are rejected."""
        if type(approved) is not bool:
            return False
        with self._lock:
            if self._event.is_set():
                return False
            self._approved = approved
            self._event.set()
            return True

    def wait(self) -> bool:
        """Wait for the GUI decision and fail closed on timeout."""
        if not self._event.wait(self.timeout_seconds):
            with self._lock:
                if not self._event.is_set():
                    self._approved = False
                    self._event.set()
            return False
        with self._lock:
            return self._approved is True


class ChatWorker(QThread):
    succeeded = Signal(str)
    failed = Signal(str)
    tool_activity = Signal(object)
    approval_requested = Signal(object)

    def __init__(
        self,
        service: ConversationService,
        prompt: str,
        *,
        tool_event_callback: Callable[[ToolTrace], None] | None = None,
    ) -> None:
        super().__init__()
        self._service = service
        self._prompt = prompt
        self._tool_event_callback = tool_event_callback

    def request_approval(self, request: ApprovalRequest) -> bool:
        """Request a GUI decision from the worker thread without touching widgets."""
        prompt = ApprovalPrompt(request)
        self.approval_requested.emit(prompt)
        return prompt.wait()

    def run(self) -> None:
        def dispatch_tool_event(trace: ToolTrace) -> None:
            self.tool_activity.emit(trace)
            if self._tool_event_callback is not None:
                self._tool_event_callback(trace)

        self._service.set_tool_event_callback(dispatch_tool_event)
        try:
            self.succeeded.emit(self._service.ask(self._prompt))
        except Exception as error:  # surfaced to the UI as a user-visible failure
            self.failed.emit(str(error))
        finally:
            self._service.set_tool_event_callback(None)
