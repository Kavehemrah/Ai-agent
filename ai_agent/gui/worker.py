"""Background worker for non-blocking model requests."""

from PySide6.QtCore import QThread, Signal

from ai_agent.core.conversation import ConversationService


class ChatWorker(QThread):
    succeeded = Signal(str)
    failed = Signal(str)
    tool_activity = Signal(object)

    def __init__(self, service: ConversationService, prompt: str) -> None:
        super().__init__()
        self._service = service
        self._prompt = prompt

    def run(self) -> None:
        self._service.set_tool_event_callback(self.tool_activity.emit)
        try:
            self.succeeded.emit(self._service.ask(self._prompt))
        except Exception as error:  # surfaced to the UI as a user-visible failure
            self.failed.emit(str(error))
        finally:
            self._service.set_tool_event_callback(None)
