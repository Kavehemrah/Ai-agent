"""Google Gemini adapter. SDK-specific types stay inside this module."""

from collections.abc import Sequence
from typing import Any

from google import genai
from google.genai import types

from ai_agent.core.errors import ProviderError
from ai_agent.core.models import Message
from ai_agent.core.tool_models import (\n    REQUIRE_TOOL_CALL_MARKER,\n    ModelTurn,\n    ToolCall,\n    ToolTrace,\n)


class GeminiProvider:
    TRANSIENT_STATUS_CODES = {408, 425, 429, 500, 502, 503, 504, 529}
    DAILY_QUOTA_MARKERS = (
        "per day limit exceeded",
        "requests per day",
        "daily limit",
    )

    def __init__(self, *, api_key: str, model: str, timeout_ms: int = 60_000) -> None:
        if not api_key:
            raise ValueError("A Gemini API key is required.")
        self.model = model
        self.client = genai.Client(
            api_key=api_key,
            http_options=types.HttpOptions(timeout=timeout_ms),
        )

    @staticmethod
    def _retry_after(error: Exception) -> float | None:
        response_obj = getattr(error, "response", None)
        headers = getattr(response_obj, "headers", {}) or {}
        raw_value = headers.get("Retry-After") if hasattr(headers, "get") else None
        if raw_value is not None:
            try:
                return max(0.0, float(raw_value))
            except (TypeError, ValueError):
                pass

        details = getattr(error, "details", None) or []
        for detail in details:
            retry_info = detail if isinstance(detail, dict) else {}
            duration = retry_info.get("retryDelay")
            if isinstance(duration, str) and duration.endswith("s"):
                try:
                    return max(0.0, float(duration[:-1]))
                except ValueError:
                    continue
        return None

    @classmethod
    def _is_transient(cls, error: Exception, status: object) -> bool:
        message = str(error).lower()
        if any(marker in message for marker in cls.DAILY_QUOTA_MARKERS):
            return False
        if status in cls.TRANSIENT_STATUS_CODES:
            return True
        exception_name = type(error).__name__.lower()
        return any(
            marker in exception_name
            for marker in ("timeout", "connection", "network")
        )

    @staticmethod
    def _field(value: Any, name: str, default: Any = None) -> Any:
        if isinstance(value, dict):
            return value.get(name, default)
        return getattr(value, name, default)

    @staticmethod
    def _contents(
        messages: Sequence[Message], tool_trace: Sequence[ToolTrace]
    ) -> list[Any]:
        contents: list[Any] = [
            {
                "role": "model" if message.role == "assistant" else "user",
                "parts": [{"text": message.content}],
            }
            for message in messages
        ]
        index = 0
        while index < len(tool_trace):
            trace = tool_trace[index]
            if trace.provider_state is None:
                contents.append({
                    "role": "model",
                    "parts": [{
                        "function_call": {
                            "id": trace.call.id,
                            "name": trace.call.name,
                            "args": trace.call.arguments,
                        }
                    }],
                })
                contents.append({
                    "role": "user",
                    "parts": [{
                        "function_response": {
                            "id": trace.result.call_id,
                            "name": trace.result.name,
                            "response": {
                                "content": trace.result.content,
                                "is_error": trace.result.is_error,
                            },
                        }
                    }],
                })
                index += 1
                continue

            provider_state = trace.provider_state
            response_parts = []
            while (
                index < len(tool_trace)
                and tool_trace[index].provider_state is provider_state
            ):
                result = tool_trace[index].result
                response_parts.append({
                    "function_response": {
                        "id": result.call_id,
                        "name": result.name,
                        "response": {
                            "content": result.content,
                            "is_error": result.is_error,
                        },
                    }
                })
                index += 1

            # Preserve the exact model Content object, including thought_signature
            # and the original ordering of all parts returned by Gemini.
            contents.append(provider_state)
            contents.append({"role": "user", "parts": response_parts})
        return contents

    def generate_turn(
        self,
        messages: Sequence[Message],
        *,
        system_instruction: str,
        temperature: float,
        tool_declarations: Sequence[dict[str, Any]],
        tool_trace: Sequence[ToolTrace],
    ) -> ModelTurn:
        declarations = [
            {
                "name": declaration["name"],
                "description": declaration["description"],
                "parameters": declaration["parameters"],
            }
            for declaration in tool_declarations
        ]
        require_tool_call = REQUIRE_TOOL_CALL_MARKER in system_instruction
        clean_instruction = system_instruction.replace(
            REQUIRE_TOOL_CALL_MARKER, ""
        ).strip()
        config: dict[str, Any] = {
            "system_instruction": clean_instruction,
            "temperature": temperature,
        }
        if declarations:
            config["tools"] = [{"function_declarations": declarations}]
            config["tool_config"] = {
                "function_calling_config": {
                    "mode": "ANY" if require_tool_call else "AUTO"
                }
            }
        try:
            response = self.client.models.generate_content(
                model=self.model,
                contents=self._contents(messages, tool_trace),
                config=config,
            )
        except Exception as error:
            status = getattr(error, "code", None) or getattr(error, "status_code", None)
            raise ProviderError(
                f"Gemini request failed: {error}",
                transient=self._is_transient(error, status),
                retry_after=self._retry_after(error),
            ) from error

        calls: list[ToolCall] = []
        text_parts: list[str] = []
        provider_state: Any = None
        candidates = self._field(response, "candidates", []) or []
        for candidate in candidates:
            content = self._field(candidate, "content")
            for part in self._field(content, "parts", []) or []:
                text_value = self._field(part, "text")
                if isinstance(text_value, str) and text_value.strip():
                    text_parts.append(text_value)
                function_call = self._field(part, "function_call")
                if function_call is not None:
                    provider_state = content
                    name = self._field(function_call, "name", "")
                    arguments = self._field(function_call, "args", {}) or {}
                    call_id = self._field(function_call, "id") or f"call-{len(calls) + 1}"
                    if isinstance(name, str) and isinstance(arguments, dict):
                        calls.append(ToolCall(str(call_id), name, arguments))

        response_text = "\n".join(text_parts).strip()
        if not response_text and not calls:
            response_text = self._field(response, "text", "") or ""
        if not response_text.strip() and not calls:
            raise ProviderError("Gemini returned an empty response.")
        return ModelTurn(
            text=response_text,
            tool_calls=tuple(calls),
            provider_state=provider_state,
        )

    def generate(
        self,
        messages: Sequence[Message],
        *,
        system_instruction: str,
        temperature: float,
    ) -> str:
        turn = self.generate_turn(
            messages,
            system_instruction=system_instruction,
            temperature=temperature,
            tool_declarations=(),
            tool_trace=(),
        )
        if turn.tool_calls or not turn.text.strip():
            raise ProviderError("Gemini returned an unexpected tool-only response.")
        return turn.text
