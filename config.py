import os

from dotenv import load_dotenv

load_dotenv()

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")

MODEL_NAME = "gemini-3.8-flash"

if not GEMINI_API_KEY:
    raise RuntimeError("GEMINI_API_KEY not found!")
