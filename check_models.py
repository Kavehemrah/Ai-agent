"""Check available Gemini models and verify a real generation request."""

from google import genai
from google.genai import types

from config import get_settings


def main() -> None:
    settings = get_settings()
    client = genai.Client(
        api_key=settings.gemini_api_key,
        http_options=types.HttpOptions(timeout=120_000),
    )

    print("\nAvailable Gemini models supporting generateContent:\n")
    available_models: list[str] = []
    for model in client.models.list():
        actions = getattr(model, "supported_actions", []) or []
        if "generateContent" in actions:
            name = model.name or ""
            available_models.append(name)
            print(name)

    configured_model = settings.model_name
    print(f"\nConfigured model: {configured_model}")
    if not any(name.removeprefix("models/") == configured_model for name in available_models):
        print("WARNING: configured model was not found in the available model list.")

    print("\nTesting an actual generateContent request...")
    try:
        response = client.models.generate_content(
            model=configured_model,
            contents="Reply with exactly: OK",
            config=types.GenerateContentConfig(max_output_tokens=16),
        )
        print(f"Generation succeeded: {response.text!r}")
    except Exception as error:
        print(f"Generation failed: {type(error).__module__}.{type(error).__name__}: {error!r}")
        raise


if __name__ == "__main__":
    main()
