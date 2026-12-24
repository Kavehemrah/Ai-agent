"""Provider-neutral conversational service with optional persistence."""

from collections.abc import Callable, Sequence
from threading import Event

from ai_agent.core.errors import ConversationCancelled
from ai_agent.core.models import Message
from ai_agent.core.retry import RetryPolicy
from ai_agent.providers.base import ModelProvider


class ConversationService:
    def __init__(
        self,
        provider: ModelProvider,
        *,
        system_instruction: str,
        temperature: float = 0.2,
        max_history_messages: int = 40,
        retry_policy: RetryPolicy | None = None,
        cancellation_event: Event | None = None,
        initial_history: Sequence[Message] = (),
        persist_turn: Callable[[Message, Message], None] | None = None,
    ) -> None:
        if max_history_messages < 2:
            raise ValueError("max_history_messages must be at least 2.")
        self.provider = provider
        self.system_instruction = system_instruction
        self.temperature = temperature
        self.max_history_messages = max_history_messages - (max_history_messages % 2)
        self.retry_policy = retry_policy or RetryPolicy()
        self.cancellation_event = cancellation_event or Event()
        self.persist_turn = persist_turn
        self._history = list(initial_history)[-self.max_history_messages :]
        if len(self._history) % 2:
            raise ValueError("Initial history must contain complete user/assistant turns.")
        for index, message in enumerate(self._history):
            expected_role = "user" if index % 2 == 0 else "assistant"
            if message.role != expected_role:
                raise ValueError("Initial history must alternate user and assistant messages.")

    @property
    def history(self) -> tuple[Message, ...]:
        return tuple(self._history)

    def ask(self, question: str) -> str:
        if self.cancellation_event.is_set():
            raise ConversationCancelled("Conversation was cancelled.")
        user_message = Message(role="user", content=question)
        request_messages = [*self._history, user_message]
        answer = self.retry_policy.run(
            lambda: self.provider.generate(
                request_messages,
                system_instruction=self.system_instruction,
                temperature=self.temperature,
            )
        )
        if not answer or not answer.strip():
            raise ValueError("Provider returned an empty response.")
        assistant_message = Message(role="assistant", content=answer)
        if self.persist_turn is not None:
            self.persist_turn(user_message, assistant_message)
        self._history.extend((user_message, assistant_message))
        if len(self._history) > self.max_history_messages:
            self._history = self._history[-self.max_history_messages :]
        return answer
