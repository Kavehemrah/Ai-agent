import time

from google import genai
from google.genai import types

from config import GEMINI_API_KEY, MODEL_NAME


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
"""


def ask_agent(chat, question, max_retries=3):

    for attempt in range(max_retries):
        try:
            response = chat.send_message(question)

            return response.text or "پاسخی از مدل دریافت نشد."

        except Exception as error:

            error_message = str(error).lower()

            temporary_error = (
                "503" in error_message
                or "unavailable" in error_message
                or "disconnected" in error_message
                or "timeout" in error_message
            )

            if temporary_error and attempt < max_retries - 1:
                wait_time = 2 ** (attempt + 1)

                print(
                    f"\nارتباط با Gemini موقتاً برقرار نشد. "
                    f"تلاش مجدد در {wait_time} ثانیه..."
                )

                time.sleep(wait_time)

            else:
                return f"خطا در ارتباط با Gemini: {error}"


def main():

    client = genai.Client(
        api_key=GEMINI_API_KEY
    )

    # ایجاد یک نشست مکالمه با حافظه
    chat = client.chats.create(
        model=MODEL_NAME,
        config=types.GenerateContentConfig(
            system_instruction=SYSTEM_PROMPT,
            temperature=0.2,
        ),
    )

    print("=" * 55)
    print("PyAgent - Python Programming Assistant")
    print("=" * 55)
    print("دستیار برنامه‌نویسی پایتون آماده است.")
    print("برای خروج، عبارت exit یا خروج را وارد کنید.")

    while True:

        try:
            question = input("\nYou: ").strip()

            if not question:
                continue

            if question.lower() in ["exit", "quit", "خروج"]:
                print("\nPyAgent: Goodbye!")
                break

            answer = ask_agent(chat, question)

            print("\nPyAgent:")
            print(answer)

        except KeyboardInterrupt:
            print("\n\nبرنامه متوقف شد.")
            break


if __name__ == "__main__":
    main()
