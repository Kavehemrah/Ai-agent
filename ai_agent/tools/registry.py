"""Strict registry for explicitly allowed, bounded tool execution."""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from ai_agent.core.tool_models import ToolCall, ToolResult
from ai_agent.security.approvals import ApprovalGate

ToolHandler = Callable[..., str]


@dataclass(frozen=True, slots=True)
class ToolDefinition:
    name: str
    description: str
    parameters: dict[str, Any]
    handler: ToolHandler
    requires_approval: bool = False


class ToolRegistry:
    """Validate model arguments and execute only explicitly registered tools."""

    def __init__(
        self,
        definitions: tuple[ToolDefinition, ...] | list[ToolDefinition],
        *,
        max_result_chars: int = 12_000,
        approval_gate: ApprovalGate | None = None,
    ) -> None:
        if max_result_chars <= 0:
            raise ValueError("max_result_chars must be positive.")
        self.max_result_chars = max_result_chars
        self.approval_gate = approval_gate
        self._definitions: dict[str, ToolDefinition] = {}
        for definition in definitions:
            if not definition.name or definition.name in self._definitions:
                raise ValueError("Tool names must be non-empty and unique.")
            self._definitions[definition.name] = definition

    @property
    def definitions(self) -> tuple[ToolDefinition, ...]:
        return tuple(self._definitions.values())

    def provider_declarations(self) -> list[dict[str, Any]]:
        """Return JSON-schema declarations without exposing Python handlers."""
        return [
            {
                "name": item.name,
                "description": item.description,
                "parameters": item.parameters,
            }
            for item in self._definitions.values()
        ]

    def execute(self, call: ToolCall) -> ToolResult:
        definition = self._definitions.get(call.name)
        if definition is None:
            return ToolResult(
                call.id, call.name, "Tool is not available in this session.", True
            )
        try:
            arguments = self._validate_arguments(definition, call.arguments)
            if definition.requires_approval:
                if self.approval_gate is None:
                    return ToolResult(
                        call.id, call.name,
                        "Approval is required but no approval gate is configured.", True
                    )
                if not self.approval_gate.request(call, arguments):
                    return ToolResult(
                        call.id, call.name, "Operation was not approved by the user.", True
                    )
            output = definition.handler(**arguments)
            if not isinstance(output, str):
                raise TypeError("Tool handler must return text.")
            output = self._bound_text(output)
            return ToolResult(call.id, call.name, output)
        except Exception as error:
            return ToolResult(
                call.id,
                call.name,
                self._bound_text(
                    f"Tool execution failed: {type(error).__name__}: {error}"
                ),
                True,
            )

    def _bound_text(self, content: str) -> str:
        marker = "\n[نتیجه کوتاه شد]"
        if len(content) <= self.max_result_chars:
            return content
        if self.max_result_chars <= len(marker):
            return content[: self.max_result_chars]
        return content[: self.max_result_chars - len(marker)] + marker

    @staticmethod
    def _validate_arguments(
        definition: ToolDefinition, arguments: dict[str, Any]
    ) -> dict[str, Any]:
        if not isinstance(arguments, dict):
            raise ValueError("Tool arguments must be an object.")
        if any(not isinstance(key, str) for key in arguments):
            raise ValueError("Tool argument names must be strings.")
        schema = definition.parameters
        properties = schema.get("properties", {})
        required = schema.get("required", [])
        if not isinstance(properties, dict) or not isinstance(required, list):
            raise ValueError("Tool schema is invalid.")
        unknown = set(arguments) - set(properties)
        missing = set(required) - set(arguments)
        if unknown or missing:
            raise ValueError(
                f"Invalid arguments (unknown={sorted(unknown)}, missing={sorted(missing)})."
            )
        validated: dict[str, Any] = {}
        for name, value in arguments.items():
            expected = properties[name].get("type")
            if expected == "string" and not isinstance(value, str):
                raise ValueError(f"Argument '{name}' must be a string.")
            if expected == "integer" and (not isinstance(value, int) or isinstance(value, bool)):
                raise ValueError(f"Argument '{name}' must be an integer.")
            if expected == "number" and (
                not isinstance(value, (int, float)) or isinstance(value, bool)
            ):
                raise ValueError(f"Argument '{name}' must be a number.")
            if expected == "boolean" and not isinstance(value, bool):
                raise ValueError(f"Argument '{name}' must be a boolean.")
            validated[name] = value
        # Reject non-JSON values before handing arguments to application code.
        json.dumps(validated, ensure_ascii=False)
        return validated
