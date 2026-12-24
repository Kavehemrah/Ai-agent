"""PyAgent desktop entry point (CLI remains available with --cli)."""

import argparse
from pathlib import Path

from ai_agent.core.conversation import ConversationService
from ai_agent.providers.factory import create_gemini_provider
from ai_agent.storage.sessions import SQLiteSessionRepository
from config import get_settings

SYSTEM_PROMPT = """
تو PyAgent هستی؛ یک دستیار هوشمند برای برنامه‌نویسی پایتون.

قابلیت‌های فعلی:
- پاسخ‌گویی فنی و آموزش مفاهیم پایتون
- پیشنهاد معماری و طراحی نرم‌افزار
- تولید، توضیح و بازبینی کدی که کاربر در گفتگو ارائه می‌کند
- تحلیل خطاها بر اساس متن خطا و اطلاعاتی که کاربر ارائه می‌دهد

محدودیت‌های فعلی را صادقانه بیان کن:
- اگر کاربر پوشه پروژه‌ای انتخاب نکرده باشد، به فایل‌های پروژه دسترسی نداری. در صورت انتخاب پروژه، فقط ابزارهای صریحاً فعال‌شده و فقط‌خواندنی در اختیار توست.
- نمی‌توانی کد را روی رایانه کاربر اجرا یا تست کنی.
- در این نسخه نمی‌توانی فایل ایجاد، ویرایش یا حذف کنی و فرمان سیستمی اجرا کنی.
- هرگز ادعا نکن پروژه‌ای را اسکن کرده‌ای، کدی را اجرا کرده‌ای
  یا تغییری اعمال کرده‌ای؛ مگر اینکه ابزار مربوطه در اختیار تو باشد
  و عملیات واقعاً انجام شده باشد. فقط پس از موفقیت ابزار خواندن، محتوای
  فایل را بررسی‌شده تلقی کن.
- کد تولیدشده را تست‌شده معرفی نکن، مگر نتیجه اجرای واقعی تست
  در اختیار تو باشد.

روش پاسخ‌گویی:
- همیشه به زبان فارسی پاسخ بده، مگر کاربر زبان دیگری بخواهد.
- دقیق، فنی و متناسب با سطح سؤال پاسخ بده؛ از توضیحات غیرضروری پرهیز کن.
- هنگام ارائه کد چندفایلی، مسیر و نقش فایل‌ها را مشخص کن.
- اگر نیازمندی‌های مهمی نامشخص‌اند، قبل از انتخاب معماری یا فناوری،
  سؤال روشن‌کننده بپرس.
- درباره نوع رابط کاربری، کاربران، استقرار، امنیت و مقیاس‌پذیری
  فرض قطعی نساز؛ فرض‌های ضروری را صریح اعلام کن.
- پیام‌های قبلی مکالمه را در پاسخ‌های بعدی در نظر بگیر.
""".strip()


def main() -> None:
    parser = argparse.ArgumentParser(description="PyAgent")
    parser.add_argument(
        "--cli",
        action="store_true",
        help="Run the terminal interface instead of the desktop interface.",
    )
    args = parser.parse_args()

    settings = get_settings()
    provider = create_gemini_provider(
        api_key=settings.gemini_api_key,
        model=settings.model_name,
    )

    if args.cli:
        from ai_agent.cli.app import run_cli

        service = ConversationService(
            provider,
            system_instruction=SYSTEM_PROMPT,
            temperature=0.2,
        )
        run_cli(service)
        return

    from PySide6.QtWidgets import QApplication

    from ai_agent.gui.window import MainWindow

    application = QApplication([])
    application.setApplicationName("PyAgent")
    database_path = Path.home() / ".pyagent" / "sessions.sqlite3"
    repository = SQLiteSessionRepository(database_path)
    window = MainWindow(
        provider,
        repository,
        system_instruction=SYSTEM_PROMPT,
        model_name=settings.model_name,
    )
    window.show()
    application.exec()


if __name__ == "__main__":
    main()
