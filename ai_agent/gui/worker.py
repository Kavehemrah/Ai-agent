"""Background worker for non-blocking model requests."""

from collections.abc import Callable

from PySide6.QtCore import QThread, Signal

from ai_agent.core.conversation import ConversationService
from ai_agent.core.tool_models import ToolTrace


class ChatWorker(QThread):
    succeeded = Signal(str)
    failed = Signal(str)
    tool_activity = Signal(object)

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
