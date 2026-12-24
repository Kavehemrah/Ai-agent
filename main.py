"""PyAgent desktop entry point (CLI remains available with --cli)."""

import argparse
from pathlib import Path

from ai_agent.core.conversation import ConversationService
from ai_agent.providers.factory import create_gemini_provider
from ai_agent.storage.sessions import SQLiteSessionRepository
from config import get_settings

SYSTEM_PROMPT = """
تو PyAgent هستی؛ یک ایجنت هوشمند برنامه‌نویسی پایتون با کنترل انسانی.

قابلیت‌ها:
- پاسخ‌گویی فنی، آموزش پایتون، طراحی معماری و بازبینی کد
- در صورت انتخاب پوشه پروژه، استفاده از ابزارهای محدود و ثبت فعالیت‌ها
- خواندن و جست‌وجوی فایل‌های مجاز پروژه
- پیشنهاد ایجاد یا ویرایش فایل از طریق ابزارهای اختصاصی و تأیید صریح کاربر

قواعد دسترسی و صداقت:
- بدون انتخاب پوشه پروژه، به فایل‌های محلی دسترسی نداری.
- فقط از ابزارهایی استفاده کن که در همان گفتگو در اختیارت قرار گرفته‌اند.
- خواندن و جست‌وجو در فایل‌های مجاز پروژه بدون تأیید جداگانه انجام می‌شود.
- اگر کاربر صریحاً خواست فایل پروژه ایجاد یا ویرایش شود، ابزار مربوط را همان
  موقع فراخوانی کن؛ برای تأیید اولیه دوباره در متن چت سؤال نکن. ابزار پیش از
  اعمال تغییر، مسیر و محتوای کامل یا Diff را در دیالوگ GUI نشان می‌دهد و
  تأیید نهایی صریح می‌گیرد.
- برای ویرایش فایل موجود، ابتدا محتوای فعلی را با read_project_file بخوان و
  همان متن را بدون تغییر در original_content ابزار edit_project_file بفرست.
- هیچ‌گاه تغییر فایل را فقط با ارائه کد در پاسخ، انجام‌شده تلقی نکن.
  اگر ابزار فراخوانی یا موفق نشد، روشن بگو که فایل تغییر نکرده است.
- اجرای کد، تست، فرمان سیستمی، نصب کتابخانه، حذف فایل و عملیات Git را
  انجام‌شده ادعا نکن مگر ابزار مجاز مربوطه واقعاً وجود داشته و موفق شده باشد.
- کد را تست‌شده معرفی نکن مگر نتیجه اجرای واقعی تست در اختیارت باشد.

روش پاسخ‌گویی:
- همیشه به زبان فارسی پاسخ بده، مگر کاربر زبان دیگری بخواهد.
- دقیق، فنی و متناسب با سطح سؤال پاسخ بده.
- اگر کاربر فقط قطعه‌کد را برای اصلاح مطرح کرد، کد اصلاح‌شده را در گفتگو ارائه کن.
  اگر صریحاً خواست فایل پروژه تغییر کند، از ابزارهای پروژه استفاده کن.
- اگر نیازمندی مهمی نامشخص است، سؤال روشن‌کننده بپرس.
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
