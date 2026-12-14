from __future__ import annotations

import asyncio
import html as html_lib
from datetime import datetime
from io import BytesIO

from telegram import InputMediaPhoto, Update
from telegram.error import BadRequest
from telegram.ext import (
    ContextTypes,
    ConversationHandler,
    MessageHandler,
    filters,
)

from .. import crypto, db, tuit_lms
from .. import stickers, sync, ui
from ..access import admin_only, home_keyboard
from ..config import (
    DATA_DIR,
    QR_CAPTION_EVERY_SECONDS,
    QR_LIFETIME_SECONDS,
    QR_POLL_SECONDS,
    QR_SESSION_SECONDS,
    TIMEZONE,
)
from ..keyboards import (
    BTN_CREDENTIALS_CHANGE,
    BTN_CREDENTIALS_NEW,
    exact_filter,
    login_cancel_keyboard,
    login_prompt_keyboard,
    login_retry_keyboard,
    menu_button_filter,
    periods_keyboard,
    settings_menu_keyboard,
    time_settings_keyboard,
)
from ..tuit_schedule import PassportPinError, validate_passport, validate_pin
from .common import require_session
from .login import complete_login

DEBUG_DIR = DATA_DIR / "debug"

ASK_PASSPORT, ASK_PIN = range(2)

# chat_id -> bekor qilish signali (bitta vaqtda bitta login jarayoni)
_login_cancel: dict[int, asyncio.Event] = {}


def _mask_middle(value: str, keep_start: int = 2, keep_end: int = 2) -> str:
    if len(value) <= keep_start + keep_end:
        return "*" * len(value)
    return value[:keep_start] + "*" * (len(value) - keep_start - keep_end) + value[-keep_end:]


@admin_only
async def open_settings(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat_id = update.effective_chat.id
    await stickers.send(context.bot, chat_id, "settings")
    user = await db.run(db.get_user, chat_id)
    passport = crypto.decrypt_for(chat_id, user["passport_enc"]) if user["passport_enc"] else None
    pin = crypto.decrypt_for(chat_id, user["pin_enc"]) if user["pin_enc"] else None
    has_credentials = bool(passport and pin)
    has_session = bool(user["session_valid"] and user["session_enc"])

    lines: list[str] = []
    if has_credentials:
        lines.append(f"🆔 ID: <code>{_mask_middle(passport)}</code>")
        lines.append(f"🔑 PINFL: <code>{_mask_middle(pin)}</code>")
    else:
        lines.append("🆔 ID / PINFL: <i>kiritilmagan</i> — dars jadvali uchun kerak")
    lines.append("🟢 OneID sessiyasi: <b>faol</b>" if has_session else "⚪ OneID sessiyasi: <i>yo'q</i>")
    if user["last_lms_sync"]:
        try:
            last = datetime.fromisoformat(user["last_lms_sync"]).astimezone(TIMEZONE)
            lines.append(f"🔄 Oxirgi LMS yangilanish: <b>{last.strftime('%H:%M:%S')}</b>")
        except ValueError:
            pass
    text = "⚙️ <b>Sozlamalar</b>\n\n" + ui.quote(lines) + "\n👇 <i>Pastdagi tugmalardan birini tanlang</i>"

    await update.effective_message.reply_text(
        text,
        parse_mode="HTML",
        reply_markup=settings_menu_keyboard(has_credentials, has_session),
    )


@admin_only(login_required=False)
async def back_to_main(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat_id = update.effective_chat.id
    await update.effective_message.reply_text(
        "🏠 <b>Bosh menyu</b>\n<i>Bo'limni tanlang 👇</i>", parse_mode="HTML",
        reply_markup=await home_keyboard(chat_id),
    )


@admin_only
async def ask_passport(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    await update.effective_message.reply_text(
        "🆔 <b>ID / PINFL kiritish</b>  ·  <i>1 / 2-qadam</i>\n\n"
        "Passport <b>seriya va raqamini</b> yozing:\n"
        "<blockquote>Masalan: <code>AA1234567</code></blockquote>",
        parse_mode="HTML",
    )
    return ASK_PASSPORT


@admin_only
async def receive_passport(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    try:
        passport = validate_passport(update.effective_message.text or "")
    except PassportPinError as exc:
        await update.effective_message.reply_text(f"❌ {exc}\nQaytadan kiriting:")
        return ASK_PASSPORT
    context.user_data["passport"] = passport
    # Xavfsizlik: passport raqami yozilgan xabarni ham chatdan o'chiramiz.
    try:
        await update.effective_message.delete()
    except Exception:
        pass
    await update.effective_chat.send_message(
        "✅ Qabul qilindi  ·  <i>2 / 2-qadam</i>\n\n"
        "Endi <b>PINFL</b> (14 ta raqam) ni yozing:\n"
        "<blockquote>🔒 <i>Xavfsizlik uchun xabaringiz darhol o'chiriladi, "
        "ma'lumot shifrlangan holda saqlanadi.</i></blockquote>",
        parse_mode="HTML",
    )
    return ASK_PIN


@admin_only
async def receive_pin(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    try:
        pin = validate_pin(update.effective_message.text or "")
    except PassportPinError as exc:
        await update.effective_message.reply_text(f"❌ {exc}\nQaytadan kiriting:")
        return ASK_PIN

    chat_id = update.effective_chat.id
    passport = context.user_data.pop("passport", None)
    if not passport:
        await update.effective_message.reply_text("Xatolik yuz berdi, qaytadan boshlang.")
        return ConversationHandler.END

    passport_enc = crypto.encrypt_for(chat_id, passport)
    pin_enc = crypto.encrypt_for(chat_id, pin)
    await db.run(db.save_credentials, chat_id, passport_enc, pin_enc)
    await db.run(db.log_activity, chat_id, "credentials_saved")
    user = await db.run(db.get_user, chat_id)
    has_session = bool(user["session_valid"] and user["session_enc"])
    # Xavfsizlik: PINFL yozilgan xabarni chatdan o'chiramiz.
    try:
        await update.effective_message.delete()
    except Exception:
        pass
    loader = await ui.Loader(
        context.bot, chat_id, "ID/PINFL saqlandi — jadval olinmoqda",
        hints=("TUIT bilan bog'lanilmoqda…", "Darslar o'qilmoqda…", "Deyarli tayyor…"),
    ).start()
    try:
        events = await sync.refresh_schedule(context.bot, chat_id, notify=True)
    finally:
        await loader.close()
    if events:
        days = len({e.get("day_name") for e in events})
        text = (
            "✅ <b>Jadval ulandi!</b>\n\n"
            + ui.quote([
                f"📚 <b>{len(events)} ta</b> dars  ·  🗓 <b>{days}</b> kun",
                "🔒 ID/PINFL shifrlangan holda saqlandi",
            ])
            + "\nEndi 📅 <b>Dars jadvali</b> ishlaydi, foydalanuvchilarga eslatmalar ham shu jadval bo'yicha boradi."
        )
    else:
        text = (
            "✅ <b>ID/PINFL saqlandi</b> (shifrlangan holatda)\n\n"
            + ui.quote("⚠️ TUIT hozir jadval qaytarmadi. Ma'lumot to'g'riligini tekshiring — "
                       "bot birozdan keyin o'zi qayta urinadi.")
        )
    # Klaviatura ham yangilanadi: "ID / PINFL kiritish" → "almashtirish".
    await ui.send(
        context.bot, chat_id, text, effect="party" if events else None,
        reply_markup=settings_menu_keyboard(has_credentials=True, has_session=has_session),
    )
    return ConversationHandler.END


@admin_only
async def cancel_credentials(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    context.user_data.pop("passport", None)
    chat_id = update.effective_chat.id
    user = await db.run(db.get_user, chat_id)
    has_credentials = bool(user["passport_enc"] and user["pin_enc"])
    has_session = bool(user["session_valid"] and user["session_enc"])
    await update.effective_message.reply_text(
        "❎ Bekor qilindi.", reply_markup=settings_menu_keyboard(has_credentials, has_session)
    )
    return ConversationHandler.END


credentials_conversation = ConversationHandler(
    entry_points=[
        MessageHandler(exact_filter(BTN_CREDENTIALS_NEW), ask_passport),
        MessageHandler(exact_filter(BTN_CREDENTIALS_CHANGE), ask_passport),
    ],
    states={
        ASK_PASSPORT: [
            MessageHandler(filters.TEXT & ~filters.COMMAND & ~menu_button_filter(), receive_passport)
        ],
        ASK_PIN: [
            MessageHandler(filters.TEXT & ~filters.COMMAND & ~menu_button_filter(), receive_pin)
        ],
    },
    fallbacks=[MessageHandler(menu_button_filter(), cancel_credentials)],
)


def _qr_caption(seconds_left: int) -> str:
    """QR rasmi ostidagi matn. ``seconds_left`` — JORIY QR kodning qolgan
    umri (OneID'da ~30 soniya), umumiy sessiya vaqti emas."""
    seconds_left = max(seconds_left, 0)
    minutes, seconds = divmod(seconds_left, 60)
    status = (
        f"⏳ QR amal qilish muddati: <b>{minutes}:{seconds:02d}</b>  "
        f"<code>{ui.bar(seconds_left, QR_LIFETIME_SECONDS)}</code>"
        if seconds_left
        else "♻️ <b>QR yangilanmoqda…</b>"
    )
    return (
        "🔐 <b>OneID orqali kirish</b>\n\n"
        "1️⃣ Telefoningizda <b>OneID</b> (yoki Mobile ID) ilovasini oching\n"
        "2️⃣ <b>QR skaner</b> bo'limini tanlang\n"
        "3️⃣ Shu rasmdagi kodni skanerlang va <b>tasdiqlang</b>\n\n"
        f"{status}\n"
        f"<i>Har bir QR {QR_LIFETIME_SECONDS} soniya amal qiladi — muddati tugasa, "
        "yangisi shu rasmning o'rniga avtomatik chiqadi.</i>"
    )


@admin_only(login_required=False)
async def start_login(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if update.callback_query:
        await update.callback_query.answer()
    chat_id = update.effective_chat.id
    if chat_id in _login_cancel:
        await update.effective_message.reply_text(
            "⏳ Login jarayoni allaqachon ochiq — yuqoridagi QR kodni skanerlang."
        )
        return

    cancel_event = asyncio.Event()
    _login_cancel[chat_id] = cancel_event
    state: dict = {"message": None}
    loading = await ui.Loader(
        context.bot, chat_id, "OneID sahifasi tayyorlanmoqda",
        hints=("Xavfsiz brauzer ochilmoqda…", "QR kod olinmoqda…", "Deyarli tayyor…"),
    ).start()

    async def on_qr(png: bytes, seconds_left: int) -> None:
        caption = _qr_caption(seconds_left)
        if state["message"] is None:
            try:
                await loading.close()
            except Exception:
                pass
            state["message"] = await context.bot.send_photo(
                chat_id=chat_id, photo=BytesIO(png), caption=caption,
                parse_mode="HTML", reply_markup=login_cancel_keyboard(),
            )
            return
        try:
            await context.bot.edit_message_media(
                chat_id=chat_id,
                message_id=state["message"].message_id,
                media=InputMediaPhoto(BytesIO(png), caption=caption, parse_mode="HTML"),
                reply_markup=login_cancel_keyboard(),
            )
        except Exception:
            pass

    async def on_status(seconds_left: int) -> None:
        if state["message"] is None:
            return
        try:
            await context.bot.edit_message_caption(
                chat_id=chat_id, message_id=state["message"].message_id,
                caption=_qr_caption(seconds_left), parse_mode="HTML",
                reply_markup=login_cancel_keyboard(),
            )
        except Exception:
            pass

    async def on_missing(full_png: bytes, html: str, url: str) -> None:
        DEBUG_DIR.mkdir(exist_ok=True)
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        try:
            (DEBUG_DIR / f"login_{ts}.png").write_bytes(full_png)
            (DEBUG_DIR / f"login_{ts}.html").write_text(html, encoding="utf-8")
        except OSError:
            pass
        state["missing_reported"] = True
        try:
            await loading.close()
        except Exception:
            pass
        await context.bot.send_photo(
            chat_id=chat_id,
            photo=BytesIO(full_png),
            caption=(
                "😕 QR kodni sahifadan topa olmadim — TUIT/OneID sahifasi o'zgargan bo'lishi mumkin.\n"
                "Skrinshot va sahifa manbasi diagnostika uchun saqlandi (data/debug).\n"
                "Birozdan keyin qayta urinib ko'ring."
            ),
            reply_markup=login_retry_keyboard(),
        )

    try:
        storage_state = await tuit_lms.run_qr_login(
            on_qr, on_status, cancel_event.is_set, on_missing,
            timeout_seconds=QR_SESSION_SECONDS, poll_seconds=QR_POLL_SECONDS,
            status_every=QR_CAPTION_EVERY_SECONDS, qr_lifetime=QR_LIFETIME_SECONDS,
        )
    except Exception as exc:
        storage_state = None
        state["error"] = str(exc)
    finally:
        _login_cancel.pop(chat_id, None)

    async def drop_qr() -> None:
        if state["message"] is not None:
            try:
                await state["message"].delete()
            except Exception:
                pass

    if storage_state is None:
        if state.get("missing_reported"):
            return
        await drop_qr()
        try:
            await loading.close()
        except Exception:
            pass
        if cancel_event.is_set():
            text = "❎ Login bekor qilindi."
        elif state.get("error"):
            text = f"❌ Login vaqtida xatolik: {state['error'][:200]}"
        else:
            text = "⌛ QR orqali kirish vaqti tugadi. Qaytadan urinib ko'ring:"
        await context.bot.send_message(chat_id, text, reply_markup=login_retry_keyboard())
        return

    await drop_qr()
    await complete_login(context, chat_id, storage_state)


@admin_only(login_required=False)
async def cancel_login_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    chat_id = query.message.chat.id
    event = _login_cancel.get(chat_id)
    if event:
        event.set()
    await query.answer("Bekor qilinmoqda...")


@admin_only(login_required=False)
async def logout(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat_id = update.effective_chat.id
    await db.logout(chat_id)
    await db.log_activity(chat_id, "logout")
    await update.effective_message.reply_text(
        "🚪 <b>Profildan chiqdingiz</b>\n\n"
        "<blockquote>OneID sessiyasi o'chirildi. Saqlangan fan va vazifalar bazada qoladi.</blockquote>\n"
        "Qayta kirish: ⚙️ Sozlamalar → <b>🔐 Login (OneID)</b>",
        parse_mode="HTML",
        reply_markup=await home_keyboard(chat_id),
    )


@admin_only
async def open_period(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat_id = update.effective_chat.id
    storage_state = await require_session(update, chat_id)
    if storage_state is None:
        return

    msg = await ui.Loader(context.bot, chat_id, "Davrlar ro'yxati olinmoqda").start()
    try:
        result = await tuit_lms.list_semesters(storage_state)
    except Exception as exc:
        await msg.done(f"❌ <b>Xatolik:</b> <i>{html_lib.escape(str(exc)[:300])}</i>")
        return

    if not result.get("authenticated"):
        await db.run(db.invalidate_session, chat_id)
        await msg.done("⚠️ <b>Sessiya tugagan.</b>")
        await update.effective_message.reply_text(
            "Qayta kirish uchun tugmani bosing:", reply_markup=login_prompt_keyboard()
        )
        return

    options = result.get("options", [])
    if not options:
        await msg.done("📭 Davrlar ro'yxati topilmadi.")
        return

    user = await db.run(db.get_user, chat_id)
    override_id = user["selected_semester_id"]
    await msg.done(
        "🗓 <b>Davr (semestr) tanlash</b>\n\n"
        "<blockquote>Standart holatda eng yangi (joriy) davr ko'rsatiladi.\n"
        "✅ — hozirgi tanlov.</blockquote>\n"
        "👇 <i>Qaysi davr ma'lumotlarini ko'rmoqchisiz?</i>",
        reply_markup=periods_keyboard(options, result.get("current_id", ""), override_id),
    )


@admin_only
async def period_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer("✅ Davr saqlandi")
    chat_id = query.message.chat.id
    value = query.data.split(":", 1)[1]
    semester_id = None if value == "auto" else value
    await db.run(db.set_semester, chat_id, semester_id)

    user = await db.run(db.get_user, chat_id)
    storage_state = (
        crypto.decrypt_json_for(chat_id, user["session_enc"]) if user["session_enc"] else None
    )
    if storage_state is None:
        await query.edit_message_text("✅ Davr saqlandi (sessiya topilmagani uchun hozircha yangilanmadi).")
        return

    label = "🆕 joriy (avtomatik)" if semester_id is None else value
    await query.edit_message_text(f"✅ Davr saqlandi: {label}")
    loader = await ui.Loader(
        context.bot, chat_id, "Yangi davr uchun ma'lumotlar olinmoqda",
        hints=("TUIT bilan bog'lanilmoqda…", "Fan, vazifa va NB'lar olinmoqda…", "Deyarli tayyor…"),
    ).start()
    try:
        status = await sync.sync_lms(context.bot, chat_id, notify=False)
    except Exception:
        await loader.close()
        raise
    try:
        await loader.done(
            "✅ <b>Yangilandi.</b> Bo'limlarda tanlangan davr ma'lumotlari ko'rinadi."
            if status == "ok" else "⚠️ <b>Yangilab bo'lmadi</b> — sessiyani tekshiring."
        )
    except Exception:
        pass


def _time_settings_text(user) -> str:
    daily_time = f"{user['daily_notify_hour']:02d}:{user['daily_notify_minute']:02d}"
    before = user["before_class_minutes"]
    before_line = f"{before} daqiqa oldin" if before else "o'chirilgan"
    return (
        "⏰ <b>Vaqt sozlamalari</b>\n\n"
        "<blockquote>"
        f"☀️ Ertalabki jadval xabari: <b>{daily_time}</b>\n"
        f"🔔 Darsdan oldin eslatma: <b>{before_line}</b>"
        "</blockquote>\n"
        "👇 <i>1–2-qator: ertalabki vaqt · 3–4-qator: eslatma</i>"
    )


@admin_only
async def open_time_settings(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat_id = update.effective_chat.id
    user = await db.run(db.get_user, chat_id)
    daily_time = f"{user['daily_notify_hour']:02d}:{user['daily_notify_minute']:02d}"
    await update.effective_message.reply_text(
        _time_settings_text(user),
        parse_mode="HTML",
        reply_markup=time_settings_keyboard(daily_time, user["before_class_minutes"]),
    )


@admin_only
async def time_settings_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer("✅ Saqlandi")
    chat_id = query.message.chat.id
    _, kind, value = query.data.split(":", 2)

    if kind == "daily":
        hour, minute = (int(x) for x in value.split(":"))
        await db.run(db.set_daily_notify_time, chat_id, hour, minute)
    else:
        await db.run(db.set_before_class_minutes, chat_id, int(value))

    user = await db.run(db.get_user, chat_id)
    daily_time = f"{user['daily_notify_hour']:02d}:{user['daily_notify_minute']:02d}"
    try:
        await query.edit_message_text(
            _time_settings_text(user),
            parse_mode="HTML",
            reply_markup=time_settings_keyboard(daily_time, user["before_class_minutes"]),
        )
    except BadRequest as exc:
        # Allaqachon tanlangan tugma qayta bosilgan — o'zgarish yo'q.
        if "not modified" not in str(exc).lower():
            raise
