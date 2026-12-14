from __future__ import annotations

import logging

from telegram import BotCommand, Update
from telegram.error import TelegramError
from telegram.ext import Application, ContextTypes

from . import access, browser_pool, db, health
from .config import BOT_TOKEN, HEALTH_PORT
from .handlers import register
from .jobs import schedule_jobs

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logging.getLogger("httpx").setLevel(logging.WARNING)
logger = logging.getLogger(__name__)


async def on_error(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    logger.exception("Update handling failed", exc_info=context.error)
    if isinstance(update, Update) and update.effective_message:
        try:
            await update.effective_message.reply_text(
                "⚠️ Vaqtinchalik xatolik yuz berdi (masalan tarmoq kechikishi). Qaytadan urinib ko'ring."
            )
        except TelegramError:
            pass


async def post_init(app: Application) -> None:
    # PostgreSQL pool PTB'ning o'z event loop'i ichida ochilishi kerak.
    # Brauzer puli esa ataylab bu yerda ISHGA TUSHIRILMAYDI — u faqat
    # birinchi haqiqiy ehtiyojda (login yoki LMS sinxronizatsiya) lazy
    # ravishda ko'tariladi, shunda hech kim OneID orqali kirmagan bo'lsa
    # Chromium xotira band qilmaydi.
    await db.init_pool()
    await db.init_db()
    await access.refresh_admin_cache()
    await health.start(HEALTH_PORT)
    try:
        await app.bot.set_my_commands([BotCommand("start", "Bosh menyu")])
    except TelegramError:
        pass


async def post_shutdown(app: Application) -> None:
    await health.stop()
    await browser_pool.shutdown()


def main() -> None:
    try:
        import uvloop  # tezroq event loop (Linux)

        uvloop.install()
    except ImportError:
        pass
    app = (
        Application.builder()
        .token(BOT_TOKEN)
        .connect_timeout(30)
        .read_timeout(30)
        .write_timeout(30)
        .pool_timeout(30)
        .get_updates_read_timeout(40)
        # Uzoq davom etadigan amallar (QR login oynasi, LMS sinxronizatsiya)
        # boshqa foydalanuvchilarni va "Bekor qilish" tugmasini to'sib
        # qo'ymasligi uchun yangilanishlar parallel ishlanadi.
        .concurrent_updates(256)
        .connection_pool_size(64)
        .get_updates_connection_pool_size(2)
        .post_init(post_init)
        .post_shutdown(post_shutdown)
        .build()
    )
    register(app)
    schedule_jobs(app)
    app.add_error_handler(on_error)
    app.run_polling(allowed_updates=None, drop_pending_updates=False)


if __name__ == "__main__":
    main()
