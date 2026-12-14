"""TUIT LMS Telegram bot ishga tushirish nuqtasi.

Ishga tushirish:
    python run_bot.py

Talab qilinadi: .env faylida BOT_TOKEN, APP_SECRET, SUPER_ADMIN_ID, DATABASE_URL
(namuna: .env.example).
"""

from bot.bot import main

if __name__ == "__main__":
    main()
