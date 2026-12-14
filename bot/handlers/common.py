from __future__ import annotations

from telegram import Update
from telegram.ext import ContextTypes

from .. import crypto, db, sync, ui
from ..keyboards import BTN_SETTINGS, login_prompt_keyboard


async def require_session(update: Update, chat_id: int) -> dict | None:
    """OneID orqali saqlangan sessiyani (agar mavjud/amal qiladigan bo'lsa) qaytaradi."""
    user = await db.get_user(chat_id)
    if not user or not user["session_valid"] or not user["session_enc"]:
        await update.effective_message.reply_text(
            "🔐 <b>OneID sessiyasi yo'q yoki tugagan.</b>\nDavom etish uchun bir marta kiring:",
            parse_mode="HTML",
            reply_markup=login_prompt_keyboard(),
        )
        return None
    storage_state = crypto.decrypt_json_for(chat_id, user["session_enc"])
    if storage_state is None:
        await update.effective_message.reply_text(
            "Sessiya o'qilmadi, qaytadan kiring:", reply_markup=login_prompt_keyboard()
        )
        return None
    return storage_state


async def require_credentials(update: Update, chat_id: int) -> tuple[str, str] | None:
    """Saqlangan passport/PINFL ni (agar mavjud bo'lsa) qaytaradi."""
    user = await db.get_user(chat_id)
    if not user or not user["passport_enc"] or not user["pin_enc"]:
        await update.effective_message.reply_text(
            f"🆔 Avval {BTN_SETTINGS} → <b>ID / PINFL kiritish</b> bo'limida ma'lumot kiriting.",
            parse_mode="HTML",
        )
        return None
    passport = crypto.decrypt_for(chat_id, user["passport_enc"])
    pin = crypto.decrypt_for(chat_id, user["pin_enc"])
    if not passport or not pin:
        await update.effective_message.reply_text("Ma'lumot o'qilmadi, qaytadan kiriting.")
        return None
    return passport, pin


async def fresh_sync(update: Update, context: ContextTypes.DEFAULT_TYPE, chat_id: int,
                     force: bool = False) -> bool:
    """Tugma bosilganda ma'lumot har doim DOLZARB bo'lishini ta'minlaydi.

    Bazadagi ma'lumot ``LMS_FRESH_SECONDS`` (30 s) dan eski bo'lsa — darhol
    LMS'dan jonli olinadi (shuning uchun yangi yuklangan vazifa/fayl/baho
    kutmasdan ko'rinadi). Yangi bo'lsa — bazadan bir zumda. Davom etish
    mumkin bo'lsa True.
    """
    user = await db.get_user(chat_id)
    has_data = bool(await db.get_subjects(chat_id))
    if not force and has_data and sync.is_fresh(user):
        return True

    loader = await ui.Loader(
        context.bot, chat_id, "LMS'dan yangilanmoqda",
        hints=("TUIT bilan bog'lanilmoqda…", "Fan, vazifa va NB'lar olinmoqda…", "Deyarli tayyor…"),
    ).start()
    try:
        status = await sync.sync_lms(context.bot, chat_id, notify=True, only_if_stale=not force)
    finally:
        await loader.close()

    if status in ("ok", "fresh"):
        return True
    if status in ("expired", "nosession"):
        if has_data:
            await update.effective_message.reply_text(
                "⚠️ <b>TUIT sessiyasi muddati (12 soat) tugagan.</b>\n"
                "<blockquote>📦 Quyida oxirgi saqlangan ma'lumotlar ko'rsatilmoqda.</blockquote>\n"
                "Yangi baho va vazifalarni tekshirish uchun qayta kiring 👇",
                parse_mode="HTML",
                reply_markup=login_prompt_keyboard(),
            )
            return True
        await update.effective_message.reply_text(
            "⚠️ <b>TUIT sessiyasi tugagan.</b>\nQayta kirish uchun tugmani bosing:",
            parse_mode="HTML",
            reply_markup=login_prompt_keyboard(),
        )
        return False
    if has_data:
        await update.effective_message.reply_text(
            "📡 <b>TUIT hozir javob bermadi</b>\n<i>Oxirgi saqlangan ma'lumot ko'rsatilmoqda.</i>",
            parse_mode="HTML",
        )
        return True
    await update.effective_message.reply_text(
        "❌ <b>TUIT bilan bog'lanib bo'lmadi.</b>\n<i>Birozdan keyin urinib ko'ring.</i>", parse_mode="HTML"
    )
    return False
