"""One-operation, exact-argument human approval gate."""

from __future__ import annotations

import json
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from ai_agent.core.tool_models import ToolCall


@dataclass(frozen=True, slots=True)
class ApprovalRequest:
    """Immutable details shown to the user before a protected operation."""

    request_id: str
    call_id: str
    tool_name: str
    arguments_json: str


ApprovalHandler = Callable[[ApprovalRequest], bool]


class ApprovalGate:
    """Ask the user to approve each protected call; never reuse prior approvals."""

    def __init__(self, handler: ApprovalHandler) -> None:
        if not callable(handler):
            raise TypeError("An approval handler is required.")
        self._handler = handler

    @staticmethod
    def _canonical_arguments(arguments: dict[str, Any]) -> str:
        return json.dumps(
            arguments,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )

    def request(self, call: ToolCall, validated_arguments: dict[str, Any]) -> bool:
        """Return the decision for this exact call and validated argument set."""
        request = ApprovalRequest(
            request_id=str(uuid.uuid4()),
            call_id=call.id,
            tool_name=call.name,
            arguments_json=self._canonical_arguments(validated_arguments),
        )
        return self._handler(request) is True
