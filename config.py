"""Environment-backed application settings."""

import os
from dataclasses import dataclass

from dotenv import load_dotenv


@dataclass(frozen=True, slots=True)
class Settings:
    gemini_api_key: str
    model_name: str = "gemini-2.5-flash"


def get_settings() -> Settings:
    load_dotenv()
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY not found. Add it to your local .env file.")
    model_name = os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip()
    if not model_name:
        raise RuntimeError("GEMINI_MODEL cannot be empty.")
    return Settings(gemini_api_key=api_key, model_name=model_name)
