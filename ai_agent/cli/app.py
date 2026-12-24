"""Thin interactive CLI over the conversational service."""

from collections.abc import Callable

from ai_agent.core.conversation import ConversationService
from ai_agent.core.errors import AgentError

EXIT_COMMANDS = {"exit", "quit", "خروج"}


def run_cli(
    service: ConversationService,
    *,
    input_fn: Callable[[str], str] = input,
    output_fn: Callable[[str], None] = print,
) -> None:
    output_fn("PyAgent آماده است. برای خروج، exit یا خروج را وارد کنید.")
    while True:
        try:
            question = input_fn("\nYou: ").strip()
            if question.lower() in EXIT_COMMANDS:
                output_fn("PyAgent: Goodbye!")
                return
            if not question:
                continue
            output_fn(f"\nPyAgent:\n{service.ask(question)}")
        except KeyboardInterrupt:
            output_fn("\nبرنامه متوقف شد.")
            return
        except AgentError as error:
            output_fn(f"خطای ایجنت: {error}")
