"""👑 Adminlar — faqat asosiy admin uchun: admin qo'shish va o'chirish.

Qo'shish ikki yo'l bilan: Telegram'ning "foydalanuvchini tanlash" tugmasi
(``request_users`` — kontaktlardan bir bosishda) yoki chat ID'ni yozib
yuborish. Yangi admin darhol to'liq menyuni oladi (agar u botga avval
/start bosgan bo'lsa — aks holda Telegram unga xabar yuborishga ruxsat
bermaydi, u /start bosganda admin menyusini ko'radi).
"""

from __future__ import annotations

import html
import warnings

from telegram import Update
from telegram.error import TelegramError
from telegram.warnings import PTBUserWarning
from telegram.ext import (
    CallbackQueryHandler,
    ContextTypes,
    ConversationHandler,
    MessageHandler,
    filters,
)

from .. import access, db, ui
from ..config import SUPER_ADMIN_ID
from ..keyboards import (
    BTN_ADMINS,
    BTN_CANCEL,
    admin_add_keyboard,
    admin_remove_confirm_keyboard,
    admins_keyboard,
    exact_filter,
    public_menu_keyboard,
)
from .start import admin_start_text

ASK_ADMIN = 0


def _name(row) -> str:
    if row.get("full_name"):
        return html.escape(row["full_name"])
    if row.get("username"):
        return "@" + html.escape(row["username"])
    return "<i>nomaʼlum</i>"


async def _list_view() -> tuple[str, object]:
    admins = [dict(r) for r in await db.list_admins() if r["chat_id"] != SUPER_ADMIN_ID]
    lines = [
        "👑 <b>Adminlar</b>",
        f"<i>Jami: {len(admins) + 1} ta</i>",
        "",
        ui.quote(f"👑 Asosiy admin (siz) · <code>{SUPER_ADMIN_ID}</code>"),
    ]
    if admins:
        lines.append(ui.quote(f"🛡 {_name(a)} · <code>{a['chat_id']}</code>" for a in admins))
        lines.append("<i>O'chirish uchun ismni bosing, qo'shish uchun ➕ tugmasini.</i>")
    else:
        lines.append("<i>Hozircha qo'shimcha admin yo'q — ➕ tugmasi bilan qo'shing.</i>")
    return "\n".join(lines), admins_keyboard(admins)


@access.super_admin_only
async def open_admins(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    text, markup = await _list_view()
    await update.effective_message.reply_text(text, parse_mode="HTML", reply_markup=markup)


@access.super_admin_only
async def admins_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    parts = query.data.split(":")
    action = parts[1]

    if action == "list":
        await query.answer()
        text, markup = await _list_view()
        await query.edit_message_text(text, parse_mode="HTML", reply_markup=markup)
        return

    target = int(parts[2])
    if action == "del":
        await query.answer()
        await query.edit_message_text(
            f"❓ <code>{target}</code> adminlikdan olinsinmi?\n"
            "<i>U oddiy foydalanuvchi rejimiga o'tadi (faqat jadval va xabarnoma).</i>",
            parse_mode="HTML",
            reply_markup=admin_remove_confirm_keyboard(target),
        )
        return

    if action == "rm":
        await db.remove_admin(target)
        await access.refresh_admin_cache()
        await db.log_activity(query.message.chat.id, "admin_removed", str(target))
        await query.answer("🗑 Admin o'chirildi")
        try:
            user = await db.get_user(target)
            await context.bot.send_message(
                target,
                "ℹ️ Sizning admin huquqingiz olib tashlandi.\n"
                "Bot endi dars jadvali va xabarnomalar rejimida ishlaydi 🙂",
                reply_markup=public_menu_keyboard(bool(user["notifications_enabled"])),
            )
        except TelegramError:
            pass
        text, markup = await _list_view()
        await query.edit_message_text(text, parse_mode="HTML", reply_markup=markup)


@access.super_admin_only
async def ask_new_admin(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query
    await query.answer()
    await context.bot.send_message(
        query.message.chat.id,
        "➕ <b>Yangi admin qo'shish</b>\n\n"
        "👇 <b>Foydalanuvchini tanlash</b> tugmasini bosib kontaktlaringizdan tanlang,\n"
        "yoki uning <b>chat ID</b> raqamini yozib yuboring.\n\n"
        "<i>Maslahat: yangi admin avval botga /start bosgan bo'lsin.</i>",
        parse_mode="HTML",
        reply_markup=admin_add_keyboard(),
    )
    return ASK_ADMIN


async def _finish_add(update: Update, context: ContextTypes.DEFAULT_TYPE, target: int) -> int:
    me = update.effective_chat.id
    if target == SUPER_ADMIN_ID or target <= 0:
        await update.effective_message.reply_text(
            "🙂 Bu ID qo'shib bo'lmaydi.", reply_markup=await access.home_keyboard(me)
        )
        return ConversationHandler.END

    added = await db.add_admin(target, me)
    await access.refresh_admin_cache()
    await db.log_activity(me, "admin_added", str(target))

    delivered = False
    try:
        await ui.send(
            context.bot, target,
            "🎉 <b>Tabriklaymiz!</b> Sizga botda <b>admin</b> huquqi berildi.\n\n"
            + admin_start_text("do'stim", False),
            effect="party",
            reply_markup=await access.home_keyboard(target),
        )
        delivered = True
    except TelegramError:
        pass

    status = "✅ Admin qo'shildi!" if added else "ℹ️ Bu foydalanuvchi allaqachon admin."
    note = (
        "U yangi menyuni oldi 🙌" if delivered
        else "⚠️ Unga xabar yuborib bo'lmadi — u botga /start bosganda admin menyusini ko'radi."
    )
    await ui.reply(
        update.effective_message,
        f"<b>{status}</b>\n" + ui.quote([f"🆔 <code>{target}</code>", note]),
        effect="party" if added else None,
        reply_markup=await access.home_keyboard(me),
    )
    text, markup = await _list_view()
    await update.effective_message.reply_text(text, parse_mode="HTML", reply_markup=markup)
    return ConversationHandler.END


@access.super_admin_only
async def receive_shared_user(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    shared = update.effective_message.users_shared
    if not shared or not shared.users:
        return ASK_ADMIN
    return await _finish_add(update, context, shared.users[0].user_id)


@access.super_admin_only
async def receive_admin_id(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    text = (update.effective_message.text or "").strip()
    if not text.lstrip("-").isdigit():
        await update.effective_message.reply_text(
            "🔢 Chat ID faqat raqamlardan iborat bo'ladi (masalan <code>123456789</code>). Qaytadan yuboring:",
            parse_mode="HTML",
        )
        return ASK_ADMIN
    return await _finish_add(update, context, int(text))


async def cancel_add(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    await update.effective_message.reply_text(
        "❎ Bekor qilindi.", reply_markup=await access.home_keyboard(update.effective_chat.id)
    )
    return ConversationHandler.END


admins_menu_handler = MessageHandler(exact_filter(BTN_ADMINS), open_admins)
admins_callback_handler = CallbackQueryHandler(admins_callback, pattern=r"^adm:(list|del|rm)")
warnings.filterwarnings("ignore", message=".*per_message=False.*", category=PTBUserWarning)
add_admin_conversation = ConversationHandler(
    entry_points=[CallbackQueryHandler(ask_new_admin, pattern=r"^adm:add$")],
    states={
        ASK_ADMIN: [
            MessageHandler(filters.StatusUpdate.USERS_SHARED, receive_shared_user),
            MessageHandler(filters.TEXT & ~filters.COMMAND & ~exact_filter(BTN_CANCEL), receive_admin_id),
        ],
    },
    fallbacks=[
        MessageHandler(exact_filter(BTN_CANCEL), cancel_add),
        MessageHandler(filters.COMMAND, cancel_add),
    ],
    conversation_timeout=300,
)
