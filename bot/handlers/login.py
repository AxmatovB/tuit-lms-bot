"""OneID orqali kirish: 📷 QR, 🔑 login+parol (2FA bilan), 📱 telefon+SMS.

Login/parol va telefon usullarida OneID sahifasi (Playwright) xabarlar
orasida OCHIQ turadi — foydalanuvchi SMS/2FA kodni olib kelguncha. Ochiq
sessiyalar ``_sessions``da; bekor qilish, xato yoki vaqt (``LOGIN_TIMEOUT_SECONDS``)
tugaganda albatta yopiladi. Parol va kodlar yozilgan xabarlar chatdan
darhol o'chiriladi.
"""

from __future__ import annotations

import html
import logging
import re

from telegram import Update
from telegram.ext import (
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    ConversationHandler,
    MessageHandler,
    filters,
)

from .. import access, crypto, db, stickers, sync, tuit_lms, ui
from ..access import admin_only
from ..config import LOGIN_TIMEOUT_SECONDS
from ..keyboards import (
    BTN_CANCEL,
    BTN_LOGIN,
    cancel_reply_keyboard,
    exact_filter,
    login_methods_keyboard,
    login_retry_keyboard,
    menu_button_filter,
    phone_entry_keyboard,
)

logger = logging.getLogger(__name__)

PW_USER, PW_PASS, PW_2FA, PH_NUM, PH_CODE = range(5)
_sessions: dict[int, tuit_lms.LmsLogin] = {}
_TEXT = filters.TEXT & ~filters.COMMAND & ~menu_button_filter()


# ------------------------------------------------------------ umumiy

async def complete_login(context: ContextTypes.DEFAULT_TYPE, chat_id: int, storage_state: dict) -> None:
    """Har qanday usul bilan kirilgandan keyin: sessiyani saqlash, menyu, birinchi sinxronizatsiya."""
    await db.save_session(chat_id, crypto.encrypt_json_for(chat_id, storage_state))
    await db.log_activity(chat_id, "login_success")
    await stickers.send(context.bot, chat_id, "success")
    done = await ui.send(
        context.bot, chat_id,
        "✅ <b>Muvaffaqiyatli kirdingiz!</b>\n\n⏳ <i>Fanlar, vazifalar va NB'lar yuklanmoqda…</i>",
        effect="party",
        reply_markup=await access.home_keyboard(chat_id),
    )
    await ui.action(context.bot, chat_id)
    status = await sync.sync_lms(context.bot, chat_id, notify=True)
    if status == "ok":
        subjects = await db.get_subjects(chat_id)
        tasks = await db.get_tasks(chat_id)
        text = (
            "✅ <b>Muvaffaqiyatli kirdingiz!</b>\n\n"
            + ui.quote(f"📚 <b>{len(subjects)} ta</b> fan  ·  📄 <b>{len(tasks)} ta</b> vazifa yuklandi")
            + "\n👇 <i>Pastdagi menyudan bo'limni tanlang</i>"
        )
    else:
        text = (
            "✅ <b>Muvaffaqiyatli kirdingiz!</b>\n\n"
            + ui.quote("⏳ <i>Ma'lumotlar birozdan keyin avtomatik yuklanadi.</i>")
        )
    try:
        await done.edit_text(text, parse_mode="HTML")
    except Exception:
        pass


async def _close(chat_id: int) -> None:
    session = _sessions.pop(chat_id, None)
    if session:
        await session.close()


async def _delete(update: Update) -> None:
    try:
        await update.effective_message.delete()
    except Exception:
        pass


async def _fail(update: Update, context: ContextTypes.DEFAULT_TYPE, text: str) -> int:
    chat_id = update.effective_chat.id
    await _close(chat_id)
    await context.bot.send_message(chat_id, text, parse_mode="HTML",
                                   reply_markup=await access.home_keyboard(chat_id))
    await context.bot.send_message(chat_id, "Qaytadan urinib ko'rasizmi?", reply_markup=login_retry_keyboard())
    return ConversationHandler.END


async def _status(update: Update, context, text: str):
    """Holat xabari. "⏳ ..." bilan boshlansa — jonli (animatsion) loader
    qaytadi; uni ``_drop`` yopadi."""
    chat_id = update.effective_chat.id
    if text.startswith("⏳"):
        return await ui.Loader(context.bot, chat_id, text.lstrip("⏳ ").rstrip(". ")).start()
    return await context.bot.send_message(chat_id, text)


async def _drop(msg) -> None:
    if isinstance(msg, ui.Loader):
        await msg.close()
        return
    try:
        await msg.delete()
    except Exception:
        pass


@admin_only(login_required=False)
async def show_methods(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if update.callback_query:
        await update.callback_query.answer()
    await context.bot.send_message(
        update.effective_chat.id,
        "🔐 <b>OneID orqali kirish</b>\n\n"
        "<blockquote>📷 <b>QR kod</b> — OneID ilovasi bilan skanerlaysiz\n"
        "🔑 <b>Login va parol</b> — 2FA yoqilgan bo'lsa, kod ham so'raladi\n"
        "📱 <b>Telefon raqam</b> — OneID'ga ulangan raqamga SMS kod keladi</blockquote>\n"
        "👇 <i>Usulni tanlang:</i>",
        parse_mode="HTML",
        reply_markup=login_methods_keyboard(),
    )


# ------------------------------------------------------------ login + parol

@admin_only(login_required=False)
async def pw_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    await update.callback_query.answer()
    await _close(update.effective_chat.id)
    await context.bot.send_message(
        update.effective_chat.id,
        "🔑 <b>Login va parol</b>  ·  <i>1 / 2-qadam</i>\n\nOneID <b>login</b>ingizni yozing:",
        parse_mode="HTML",
        reply_markup=cancel_reply_keyboard(),
    )
    return PW_USER


async def pw_user(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    context.user_data["oneid_login"] = (update.effective_message.text or "").strip()
    await update.effective_message.reply_text(
        "🔒 <i>2 / 2-qadam</i>  ·  Endi <b>parol</b>ni yozing.\n"
        "<blockquote><i>Xavfsizlik uchun xabaringiz darhol o'chiriladi.</i></blockquote>",
        parse_mode="HTML",
    )
    return PW_PASS


async def pw_pass(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    chat_id = update.effective_chat.id
    password = update.effective_message.text or ""
    await _delete(update)
    login = context.user_data.pop("oneid_login", "")
    msg = await _status(update, context, "⏳ OneID'ga kirilmoqda...")
    try:
        await _close(chat_id)
        session = await tuit_lms.LmsLogin().open()
        _sessions[chat_id] = session
        outcome, err = await session.password_login(login, password)
    except Exception as exc:
        logger.exception("Password login failed")
        await _drop(msg)
        return await _fail(update, context, f"❌ OneID sahifasi bilan muammo: {html.escape(str(exc)[:150])}")
    await _drop(msg)
    return await _after(update, context, outcome, err, retry_state=None)


async def pw_2fa(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    chat_id = update.effective_chat.id
    code = re.sub(r"\D", "", update.effective_message.text or "")
    await _delete(update)
    session = _sessions.get(chat_id)
    if session is None:
        return await _fail(update, context, "⌛ Sessiya tugadi.")
    if not code:
        await _status(update, context, "🔢 Kod faqat raqamlardan iborat. Qaytadan yozing:")
        return PW_2FA
    msg = await _status(update, context, "⏳ Kod tekshirilmoqda...")
    try:
        outcome, err = await session.submit_2fa(code)
    except Exception as exc:
        await _drop(msg)
        return await _fail(update, context, f"❌ Xatolik: {html.escape(str(exc)[:150])}")
    await _drop(msg)
    return await _after(update, context, outcome, err, retry_state=PW_2FA)


# ------------------------------------------------------------ telefon + SMS

@admin_only(login_required=False)
async def ph_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    await update.callback_query.answer()
    await _close(update.effective_chat.id)
    await context.bot.send_message(
        update.effective_chat.id,
        "📱 <b>Telefon raqam orqali</b>\n\n"
        "OneID'ga ulangan raqamingizni yozing yoki tugmani bosib ulashing.\n"
        "Masalan: <code>90 123 45 67</code> yoki <code>+998901234567</code>",
        parse_mode="HTML",
        reply_markup=phone_entry_keyboard(),
    )
    return PH_NUM


def _phone9(text: str) -> str | None:
    digits = re.sub(r"\D", "", text or "")
    if len(digits) == 12 and digits.startswith("998"):
        digits = digits[3:]
    return digits if len(digits) == 9 else None


async def ph_num(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    chat_id = update.effective_chat.id
    # Telegram kontaktini ulashgan bo'lsa (share contact tugmasi)
    if update.effective_message.contact:
        raw = update.effective_message.contact.phone_number or ""
    else:
        raw = update.effective_message.text or ""
    phone = _phone9(raw)
    if not phone:
        await update.effective_message.reply_text(
            "📵 Raqam noto'g'ri. 9 ta raqam yozing, masalan <code>901234567</code>:", parse_mode="HTML",
            reply_markup=phone_entry_keyboard(),
        )
        return PH_NUM
    msg = await _status(update, context, "⏳ SMS kod so'ralmoqda...")
    try:
        await _close(chat_id)
        session = await tuit_lms.LmsLogin().open()
        _sessions[chat_id] = session
        outcome, err = await session.phone_send_sms(phone)
    except Exception as exc:
        logger.exception("Phone login failed")
        await _drop(msg)
        return await _fail(update, context, f"❌ OneID sahifasi bilan muammo: {html.escape(str(exc)[:150])}")
    await _drop(msg)
    if outcome == "otp":
        masked = f"+998 {phone[:2]} ***-**-{phone[-2:]}"
        await context.bot.send_message(
            chat_id, f"📩 <b>{masked}</b> raqamiga SMS kod yuborildi.\n\n🔢 Kodni yozing:", parse_mode="HTML"
        )
        return PH_CODE
    if outcome == "error":
        await _close(chat_id)
        await context.bot.send_message(
            chat_id, f"❌ {html.escape(err)}\n\nRaqamni qaytadan yozing yoki tugmani bosing:",
            parse_mode="HTML", reply_markup=phone_entry_keyboard(),
        )
        return PH_NUM
    return await _after(update, context, outcome, err, retry_state=None)


async def ph_code(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    chat_id = update.effective_chat.id
    code = re.sub(r"\D", "", update.effective_message.text or "")
    await _delete(update)
    session = _sessions.get(chat_id)
    if session is None:
        return await _fail(update, context, "⌛ Sessiya tugadi.")
    if not code:
        await _status(update, context, "🔢 Kod faqat raqamlardan iborat. Qaytadan yozing:")
        return PH_CODE
    msg = await _status(update, context, "⏳ Kod tekshirilmoqda...")
    try:
        outcome, err = await session.phone_submit_code(code)
    except Exception as exc:
        await _drop(msg)
        return await _fail(update, context, f"❌ Xatolik: {html.escape(str(exc)[:150])}")
    await _drop(msg)
    return await _after(update, context, outcome, err, retry_state=PH_CODE)


# ------------------------------------------------------------ natija

async def _after(update: Update, context: ContextTypes.DEFAULT_TYPE, outcome: str, err: str,
                 retry_state: int | None) -> int:
    chat_id = update.effective_chat.id
    session = _sessions.get(chat_id)
    if outcome == "ok" and session:
        try:
            state = await session.finish()
        finally:
            await _close(chat_id)
        await complete_login(context, chat_id, state)
        return ConversationHandler.END
    if outcome == "2fa":
        await context.bot.send_message(
            chat_id,
            "🛡 <b>Ikki bosqichli himoya (2FA)</b>\nTelefoningizga kelgan tasdiqlash kodini yozing:",
            parse_mode="HTML",
        )
        return PW_2FA
    if outcome == "error":
        if retry_state is not None:
            await context.bot.send_message(
                chat_id, f"❌ {html.escape(err)}\n\nKodni qaytadan yozing:", parse_mode="HTML"
            )
            return retry_state
        return await _fail(update, context, f"❌ {html.escape(err)}")
    return await _fail(update, context, "😕 OneID javob bermadi (vaqt tugadi).")


async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    chat_id = update.effective_chat.id
    await _close(chat_id)
    context.user_data.pop("oneid_login", None)
    if update.callback_query:
        await update.callback_query.answer()
    await context.bot.send_message(chat_id, "❎ Kirish bekor qilindi.",
                                   reply_markup=await access.home_keyboard(chat_id))
    return ConversationHandler.END


async def on_timeout(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat_id = update.effective_chat.id if update and update.effective_chat else None
    if chat_id is None:
        return
    await _close(chat_id)
    try:
        await context.bot.send_message(chat_id, f"⌛ Kirish vaqti tugadi ({LOGIN_TIMEOUT_SECONDS // 60} daqiqa).",
                                       reply_markup=await access.home_keyboard(chat_id))
    except Exception:
        pass


login_menu_handler = MessageHandler(exact_filter(BTN_LOGIN), show_methods)
login_start_callback = CallbackQueryHandler(show_methods, pattern="^login:start$")

oneid_conversation = ConversationHandler(
    entry_points=[
        CallbackQueryHandler(pw_start, pattern="^login:pw$"),
        CallbackQueryHandler(ph_start, pattern="^login:phone$"),
    ],
    states={
        PW_USER: [MessageHandler(_TEXT, pw_user)],
        PW_PASS: [MessageHandler(_TEXT, pw_pass)],
        PW_2FA: [MessageHandler(_TEXT, pw_2fa)],
        PH_NUM: [MessageHandler(_TEXT | filters.CONTACT, ph_num)],
        PH_CODE: [MessageHandler(_TEXT, ph_code)],
        ConversationHandler.TIMEOUT: [MessageHandler(filters.ALL, on_timeout),
                                      CallbackQueryHandler(on_timeout)],
    },
    fallbacks=[
        MessageHandler(exact_filter(BTN_CANCEL), cancel),
        MessageHandler(menu_button_filter(), cancel),
        CommandHandler("start", cancel),
        CallbackQueryHandler(cancel, pattern="^login:cancel$"),
    ],
    conversation_timeout=LOGIN_TIMEOUT_SECONDS,
    allow_reentry=True,
)
