"""Provider-neutral models for agent tool interactions."""

import typing
from dataclasses import dataclass, field


REQUIRE_TOOL_CALL_MARKER = "[PYAGENT_REQUIRE_TOOL_CALL]"


@dataclass(frozen=True, slots=True)
class ToolCall:
    id: str
    name: str
    arguments: dict[str, typing.Any]


@dataclass(frozen=True, slots=True)
class ToolResult:
    call_id: str
    name: str
    content: str
    is_error: bool = False


@dataclass(frozen=True, slots=True)
class ToolTrace:
    """One model-requested tool call, its result, and opaque provider state."""

    call: ToolCall
    result: ToolResult
    provider_state: typing.Any = None
    elapsed_ms: int = 0


@dataclass(frozen=True, slots=True)
class ModelTurn:
    """A provider response containing text, tool calls, and opaque continuation state."""

    text: str = ""
    tool_calls: tuple[ToolCall, ...] = field(default_factory=tuple)
    provider_state: Any = None

    def __post_init__(self) -> None:
        if not self.text.strip() and not self.tool_calls:
            raise ValueError("A model turn must contain text or at least one tool call.")
