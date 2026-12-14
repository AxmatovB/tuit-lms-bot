from __future__ import annotations

import html
import time

from telegram import Update
from telegram.ext import ContextTypes

from .. import access, db, stickers, ui
from ..keyboards import guest_menu_keyboard, login_methods_keyboard, main_menu_keyboard, public_menu_keyboard

# Ketma-ket /start spamidan himoya: 3 soniya ichidagi takroriy bosish
# e'tiborsiz qoldiriladi (avvalgi 30 soniyalik kutish butunlay olib tashlandi —
# javob darhol keladi).
_DUPLICATE_WINDOW = 3.0
_last_start: dict[int, float] = {}


def _first_name(update: Update) -> str:
    user = update.effective_user
    return html.escape(user.first_name if user and user.first_name else "do'stim")


def admin_start_text(name: str, super_admin: bool, has_session: bool | None = None,
                     has_credentials: bool | None = None) -> str:
    """Admin uchun bosh sahifa. ``has_session`` / ``has_credentials`` berilsa
    holat qatori ko'rsatiladi va "Boshlash" maslahati faqat yetishmayotgan
    qadamlar uchun chiqadi."""
    role = "👑 Asosiy admin" if super_admin else "🛡 Admin"
    features = [
        "📅 <b>Dars jadvali</b> — bugun, ertaga, shu va keyingi hafta",
        "📚 <b>Fanlarim</b> — o'qituvchilar, mavzular va fayllar",
        "📝 <b>NB larim</b> — qoldirilgan darslar va xavfsiz chegara",
        "📄 <b>Mustaqil ishlar</b> — vazifalar, muddatlar, baholar",
        "🔔 <b>Xabarnoma</b> — yangi vazifa, baho, NB, dars eslatmalari",
        "⚙️ <b>Sozlamalar</b> — ID/PINFL, OneID, davr, vaqtlar",
        "ℹ️ <b>Ma'lumotlarim</b> — profil, guruh, kontrakt",
    ]
    if super_admin:
        features.append("👑 <b>Adminlar</b> — admin qo'shish va o'chirish")
    lines = [
        f"👋 {ui.greeting()}, <b>{name}</b>!",
        f"<i>{role} · barcha imkoniyatlar ochiq</i>",
        "",
        ui.quote(features),
    ]
    if has_session is not None and has_credentials is not None:
        lines += [
            "",
            ("🟢 OneID sessiyasi faol" if has_session else "🔴 OneID sessiyasi yo'q")
            + "  ·  "
            + ("🟢 Jadval ulangan" if has_credentials else "⚪ Jadval ulanmagan"),
        ]
    steps = []
    if not has_credentials:
        steps.append("⚙️ Sozlamalar → 🆔 <b>ID / PINFL</b> — dars jadvali uchun")
    if not has_session:
        steps.append("⚙️ Sozlamalar → 🔐 <b>Login (OneID)</b> — vazifa, baho va NB uchun")
    if steps:
        lines += ["", "🚀 <b>Boshlash:</b>"] + steps
    if not has_credentials:
        lines.append("<i>Siz kiritgan jadval boshqa foydalanuvchilarga ham yuboriladi.</i>")
    else:
        lines += ["", "👇 <i>Pastdagi menyudan bo'limni tanlang</i>"]
    return "\n".join(lines)


def public_start_text(name: str, enabled: bool) -> str:
    status = "🟢 <b>yoqilgan</b>" if enabled else "⚪ <b>o'chirilgan</b>"
    return "\n".join([
        f"👋 {ui.greeting()}, <b>{name}</b>!",
        "Men sizning <b>dars jadvali yordamchingizman</b> 📚✨",
        "",
        "<b>Har kuni o'zim yuboraman:</b>",
        ui.quote([
            "☀️ <b>06:00</b> — bugungi darslaringiz",
            "⏰ <b>Darsdan 1 soat oldin</b> — eslatma (xona va vaqt bilan)",
            "🌙 <b>20:00</b> — ertangi darslar",
            "🔄 <b>Jadval o'zgarsa</b> — darhol xabar",
        ]),
        "",
        f"🔔 Xabarnoma: {status}",
        "",
        "👇 <b>Tugmalar:</b>",
        "🗓 <b>To'liq grafik</b> — haftalik jadval",
        "🔕 / 🔔 <b>Xabarnoma</b> — eslatmalarni o'chirish yoki yoqish",
    ])


async def send_home(update: Update, context: ContextTypes.DEFAULT_TYPE, with_sticker: bool = True) -> None:
    chat_id = update.effective_chat.id
    name = _first_name(update)
    message = update.effective_message
    if await access.is_admin(chat_id):
        super_admin = access.is_super_admin(chat_id)
        if with_sticker:
            await stickers.send(context.bot, chat_id, "hello")
        user = await db.get_user(chat_id)
        if not user or (not user["session_enc"] and not user["passport_enc"]):
            # Yangi admin — hali umuman ma'lumot kiritmagan
            await ui.reply(
                message,
                f"👋 {ui.greeting()}, <b>{name}</b>!\n\n"
                "🔐 Botning barcha imkoniyatlaridan foydalanish uchun avval "
                "<b>OneID</b> orqali TUIT LMS'ga kiring.\n\n"
                + ui.quote("♻️ <i>Bot sessiyani fonda yangilab, 12 soatgacha "
                           "(TUIT serveri chegarasi) faol tutadi.</i>"),
                effect="party" if with_sticker else None,
                reply_markup=guest_menu_keyboard(),
            )
            await message.reply_text("Kirish usulini tanlang 👇", reply_markup=login_methods_keyboard())
            return
        await ui.reply(
            message,
            admin_start_text(
                name, super_admin,
                has_session=bool(user["session_valid"] and user["session_enc"]),
                has_credentials=bool(user["passport_enc"] and user["pin_enc"]),
            ),
            effect="party" if with_sticker else None,
            reply_markup=main_menu_keyboard(super_admin),
        )
        return

    await db.onboard_user(chat_id)
    user = await db.get_user(chat_id)
    enabled = bool(user["notifications_enabled"])
    if with_sticker:
        await stickers.send(context.bot, chat_id, "hello")
    await ui.reply(
        message,
        public_start_text(name, enabled),
        effect="party" if with_sticker else None,
        reply_markup=public_menu_keyboard(enabled),
    )


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat_id = update.effective_chat.id
    now = time.monotonic()
    if now - _last_start.get(chat_id, 0.0) < _DUPLICATE_WINDOW:
        return
    _last_start[chat_id] = now

    tg_user = update.effective_user
    await db.set_profile(
        chat_id, tg_user.full_name if tg_user else "", tg_user.username if tg_user else None
    )
    await db.log_activity(chat_id, "start")
    await send_home(update, context)


async def fallback_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Tanilmagan matn — foydalanuvchiga o'z menyusini qayta ko'rsatamiz."""
    chat_id = update.effective_chat.id
    if await access.is_admin(chat_id):
        await update.effective_message.reply_text(
            "🙂 Pastdagi menyudan bo'limni tanlang.",
            reply_markup=await access.home_keyboard(chat_id),
        )
        return
    user = await db.get_user(chat_id)
    await update.effective_message.reply_text(
        "🙂 Men faqat tugmalar orqali ishlayman — pastdan tanlang 👇",
        reply_markup=public_menu_keyboard(bool(user["notifications_enabled"])),
    )
