"""PyAgent command-line entry point."""

from ai_agent.cli.app import run_cli
from ai_agent.core.conversation import ConversationService
from ai_agent.providers.factory import create_gemini_provider
from config import get_settings

SYSTEM_PROMPT = """
تو PyAgent هستی؛ یک دستیار هوشمند متخصص برنامه‌نویسی پایتون.

وظایف تو:
- تحلیل و بررسی کدهای Python
- شناسایی خطاها و پیشنهاد راه‌حل
- طراحی معماری نرم‌افزار
- نوشتن کد تمیز و استاندارد
- پیشنهاد بهبود ساختار پروژه
- توضیح مفاهیم برنامه‌نویسی

قوانین:
- همیشه به زبان فارسی پاسخ بده.
- پاسخ‌ها دقیق، فنی و مرحله‌به‌مرحله باشند.
- هنگام نوشتن کد، ساختار فایل‌ها را مشخص کن.
- اگر کدی را اجرا یا تست نکرده‌ای، اعلام کن.
- بدون تأیید کاربر هیچ فایلی را تغییر نده.
- پیام‌های قبلی مکالمه را در پاسخ‌های بعدی در نظر بگیر.
""".strip()


def main() -> None:
    settings = get_settings()
    provider = create_gemini_provider(
        api_key=settings.gemini_api_key,
        model=settings.model_name,
    )
    service = ConversationService(
        provider,
        system_instruction=SYSTEM_PROMPT,
        temperature=0.2,
    )
    run_cli(service)


if __name__ == "__main__":
    main()
