"""Google Gemini adapter. SDK-specific types stay inside this module."""

from collections.abc import Sequence

from google import genai
from google.genai import types

from ai_agent.core.errors import ProviderError
from ai_agent.core.models import Message


class GeminiProvider:
    TRANSIENT_STATUS_CODES = {429, 500, 502, 503, 504}

    def __init__(self, *, api_key: str, model: str, timeout_ms: int = 60_000) -> None:
        if not api_key:
            raise ValueError("A Gemini API key is required.")
        self.model = model
        self.client = genai.Client(
            api_key=api_key,
            http_options=types.HttpOptions(timeout=timeout_ms),
        )

    def generate(
        self,
        messages: Sequence[Message],
        *,
        system_instruction: str,
        temperature: float,
    ) -> str:
        contents = [
            {"role": "model" if message.role == "assistant" else "user",
             "parts": [{"text": message.content}]}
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
            transient = status in self.TRANSIENT_STATUS_CODES or isinstance(
                error, (TimeoutError, ConnectionError)
            )
            retry_after = None
            response_obj = getattr(error, "response", None)
            headers = getattr(response_obj, "headers", {}) or {}
            raw_retry_after = headers.get("Retry-After") if hasattr(headers, "get") else None
            if raw_retry_after is not None:
                try:
                    retry_after = max(0.0, float(raw_retry_after))
                except (TypeError, ValueError):
                    retry_after = None
            raise ProviderError(
                f"Gemini request failed: {error}",
                transient=transient,
                retry_after=retry_after,
            ) from error
        text = getattr(response, "text", None)
        if not text:
            raise ProviderError("Gemini returned an empty response.")
        return text
