"""Check candidate Gemini models with real, non-empty generation responses."""

from google import genai
from google.genai import types

from config import get_settings


def main() -> None:
    settings = get_settings()
    client = genai.Client(
        api_key=settings.gemini_api_key,
        http_options=types.HttpOptions(timeout=45_000),
    )

    print("\nConfigured model:", settings.model_name)
    candidates = list(
        dict.fromkeys(
            [
                settings.model_name,
                "gemini-3.6-flash",
                "gemini-3.5-flash",
                "gemini-2.5-flash",
            ]
        )
    )

    print("\nProbing models with a real generateContent request:")
    for model_name in candidates:
        print(f"\n[{model_name}] testing...", flush=True)
        try:
            response = client.models.generate_content(
                model=model_name,
                contents="Reply with exactly: OK",
                config=types.GenerateContentConfig(max_output_tokens=16),
            )
        except Exception as error:
            status = getattr(error, "code", None) or getattr(error, "status_code", None)
            print(
                f"FAILED | type={type(error).__name__} | status={status} | {error}",
                flush=True,
            )
            continue

        response_text = getattr(response, "text", None)
        if not isinstance(response_text, str) or not response_text.strip():
            candidates_info = [
                {
                    "finish_reason": getattr(candidate, "finish_reason", None),
                    "content": getattr(candidate, "content", None),
                }
                for candidate in (getattr(response, "candidates", None) or [])
            ]
            print(
                f"EMPTY_RESPONSE | candidates={candidates_info!r}",
                flush=True,
            )
            continue

        print(f"SUCCESS | response={response_text!r}", flush=True)
        print(f"\nWORKING_MODEL={model_name}")
        return

    print("\nNo candidate model returned usable text.")
    raise SystemExit(1)


if __name__ == "__main__":
    main()
