"""Construction seam for selecting a provider."""

from ai_agent.providers.gemini import GeminiProvider


def create_gemini_provider(*, api_key: str, model: str) -> GeminiProvider:
    return GeminiProvider(api_key=api_key, model=model)
