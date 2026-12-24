"""Provider contract used by the conversational core."""

from collections.abc import Sequence
from typing import Protocol

from ai_agent.core.models import Message


class ModelProvider(Protocol):
    def generate(
        self,
        messages: Sequence[Message],
        *,
        system_instruction: str,
        temperature: float,
    ) -> str:
        """Generate one assistant response from the supplied conversation."""
