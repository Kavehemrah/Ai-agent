"""Google Gemini adapter. SDK-specific types stay inside this module."""

from collections.abc import Sequence

from google import genai
from google.genai import types

from ai_agent.core.errors import ProviderError
from ai_agent.core.models import Message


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

    def generate(
        self,
        messages: Sequence[Message],
        *,
        system_instruction: str,
        temperature: float,
    ) -> str:
        contents = [
            {
                "role": "model" if message.role == "assistant" else "user",
                "parts": [{"text": message.content}],
            }
            for message in messages
        ]
        try:
            response = self.client.models.generate_content(
                model=self.model,
                contents=contents,
                config=types.GenerateContentConfig(
                    system_instruction=system_instruction,
                    temperature=temperature,
                ),
            )
        except Exception as error:
            status = getattr(error, "code", None) or getattr(error, "status_code", None)
            raise ProviderError(
                f"Gemini request failed: {error}",
                transient=self._is_transient(error, status),
                retry_after=self._retry_after(error),
            ) from error

        response_text = getattr(response, "text", None)
        if not isinstance(response_text, str) or not response_text.strip():
            raise ProviderError("Gemini returned an empty response.")
        return response_text
