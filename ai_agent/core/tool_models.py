"""Provider-neutral models for agent tool interactions."""

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True, slots=True)
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any]


@dataclass(frozen=True, slots=True)
class ToolResult:
    call_id: str
    name: str
    content: str
    is_error: bool = False


@dataclass(frozen=True, slots=True)
class ToolTrace:
    """One model-requested tool call and the result returned to the model."""

    call: ToolCall
    result: ToolResult
