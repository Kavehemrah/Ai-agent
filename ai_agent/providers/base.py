"""Provider contract used by the conversational core."""

from collections.abc import Sequence
from typing import Any, Protocol

from ai_agent.core.models import Message
from ai_agent.core.tool_models import ModelTurn, ToolTrace


class ModelProvider(Protocol):
    def generate(
        self,
        messages: Sequence[Message],
        *,
        system_instruction: str,
        temperature: float,
    ) -> str:
        """Generate one assistant response without tools."""

    def generate_turn(
        self,
        messages: Sequence[Message],
        *,
        system_instruction: str,
        temperature: float,
        tool_declarations: Sequence[dict[str, Any]],
        tool_trace: Sequence[ToolTrace],
    ) -> ModelTurn:
        """Generate one response while preserving the current tool interaction trace."""
