from __future__ import annotations

from telegram import Update
from telegram.ext import CallbackQueryHandler, ContextTypes, MessageHandler

from .. import db, ui
from ..access import admin_only
from ..keyboards import (
    BTN_NOTIFY,
    BTN_NOTIFY_OFF,
    BTN_NOTIFY_ON,
    exact_filter,
    notifications_keyboard,
    public_menu_keyboard,
)

_ADMIN_ON = (
    "🔔 <b>Xabarnoma</b> · 🟢 yoqilgan\n\n"
    "<b>Sizga avtomatik keladi:</b>\n"
    "<blockquote>🆕 Yangi vazifa\n"
    "🎓 Qo'yilgan baho\n"
    "📤 Qabul qilingan fayl\n"
    "⚠️ Yangi NB\n"
    "🔄 Jadval o'zgarishi</blockquote>\n"
    "<blockquote>☀️ Ertalabki jadval\n"
    "⏰ Darsdan oldin eslatma\n"
    "🌙 Ertangi darslar (20:00)</blockquote>\n"
    "<i>Vaqtlarni ⚙️ Sozlamalar → ⏰ Vaqt sozlamalari'da o'zgartirasiz.</i>"
)
_ADMIN_OFF = (
    "🔕 <b>Xabarnoma</b> · ⚪ o'chirilgan\n\n"
    "<blockquote>Hozir sizga hech qanday eslatma va yangilik kelmaydi.</blockquote>\n"
    "Yoqish uchun tugmani bosing 👇"
)

_PUBLIC_ON = (
    "🔔 <b>Xabarnoma yoqildi!</b> 🎉\n\n"
    "<blockquote>☀️ <b>06:00</b> — bugungi darslar\n"
    "⏰ <b>Darsdan 1 soat oldin</b> — eslatma\n"
    "🌙 <b>20:00</b> — ertangi darslar</blockquote>\n"
    "Endi hech bir darsni o'tkazib yubormaysiz 😉"
)
_PUBLIC_OFF = (
    "🔕 <b>Xabarnoma o'chirildi.</b>\n\n"
    "<blockquote>Endi ertalabki, kechki va darsdan oldingi xabarlar kelmaydi.</blockquote>\n"
    "Istalgan vaqtda <b>🔔 Xabarnomani yoqish</b> tugmasi bilan qaytarishingiz mumkin."
)


@admin_only
async def open_notifications(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = await db.get_user(update.effective_chat.id)
    enabled = bool(user["notifications_enabled"])
    await update.effective_message.reply_text(
        _ADMIN_ON if enabled else _ADMIN_OFF, parse_mode="HTML",
        reply_markup=notifications_keyboard(enabled),
    )


@admin_only
async def toggle_notifications_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    chat_id = query.message.chat.id
    user = await db.get_user(chat_id)
    new_state = not bool(user["notifications_enabled"])
    await db.set_notifications(chat_id, new_state)
    await db.log_activity(chat_id, "notifications_toggle", str(new_state))
    await query.answer("🔔 Xabarnoma yoqildi!" if new_state else "🔕 Xabarnoma o'chirildi")
    await query.edit_message_text(
        _ADMIN_ON if new_state else _ADMIN_OFF, parse_mode="HTML",
        reply_markup=notifications_keyboard(new_state),
    )


async def _public_set(update: Update, enabled: bool) -> None:
    chat_id = update.effective_chat.id
    await db.set_notifications(chat_id, enabled)
    await db.log_activity(chat_id, "notifications_toggle", str(enabled))
    await ui.reply(
        update.effective_message,
        _PUBLIC_ON if enabled else _PUBLIC_OFF,
        effect="party" if enabled else None,
        reply_markup=public_menu_keyboard(enabled),
    )


async def public_notify_off(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await _public_set(update, False)


async def public_notify_on(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await _public_set(update, True)


notifications_menu_handler = MessageHandler(exact_filter(BTN_NOTIFY), open_notifications)
notifications_callback_handler = CallbackQueryHandler(toggle_notifications_callback, pattern="^notif:toggle$")
public_off_handler = MessageHandler(exact_filter(BTN_NOTIFY_OFF), public_notify_off)
public_on_handler = MessageHandler(exact_filter(BTN_NOTIFY_ON), public_notify_on)
