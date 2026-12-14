"""Rollar: super admin, admin va oddiy foydalanuvchi.

- **Super admin** (``.env`` dagi ``SUPER_ADMIN_ID``) — hamma narsa +
  boshqa adminlarni qo'shish/o'chirish.
- **Admin** (``admins`` jadvali) — botning to'liq imkoniyatlari (LMS login,
  NB, vazifalar, fanlar, sozlamalar).
- **Oddiy foydalanuvchi** — faqat dars jadvali (to'liq grafik) va
  xabarnomalar (darsdan 1 soat oldin, ertalab 06:00, kechqurun ertangi
  darslar). Jadval admin kiritgan ID/PINFL orqali olinadi.

Admin ro'yxati xotirada keshlanadi (har xabarda bazaga bormaslik uchun) va
qo'shish/o'chirishda darhol yangilanadi.
"""

from __future__ import annotations

from functools import wraps

from telegram import Update
from telegram.ext import ContextTypes

from . import db
from .config import SUPER_ADMIN_ID

_admin_cache: set[int] | None = None


async def refresh_admin_cache() -> set[int]:
    global _admin_cache
    _admin_cache = await db.admin_ids()
    return _admin_cache


async def admin_set() -> set[int]:
    if _admin_cache is None:
        await refresh_admin_cache()
    return {SUPER_ADMIN_ID} | (_admin_cache or set())


def is_super_admin(chat_id: int | None) -> bool:
    return chat_id == SUPER_ADMIN_ID


async def is_admin(chat_id: int | None) -> bool:
    if chat_id is None:
        return False
    return chat_id in await admin_set()


def has_session(user) -> bool:
    return bool(user and user["session_valid"] and user["session_enc"])


async def home_keyboard(chat_id: int):
    """Foydalanuvchi holatiga mos bosh klaviatura:
    admin → har doim to'liq menyu (sessiya tugasa ham saqlangan ma'lumotlar ochiq),
    oddiy foydalanuvchi → grafik + xabarnoma."""
    from .keyboards import main_menu_keyboard, public_menu_keyboard

    if await is_admin(chat_id):
        # Admin har doim to'liq menyuni ko'rishi kerak — dars jadvali va kesh
        # ma'lumotlar OneID sessiyasi tugasa ham ishlashda davom etadi.
        return main_menu_keyboard(is_super_admin(chat_id))
    user = await db.get_user(chat_id)
    return public_menu_keyboard(bool(user["notifications_enabled"]))


async def ask_login(update: Update) -> None:
    """Admin kirmagan (yoki sessiya tugagan) — login taklif qilamiz."""
    from .keyboards import login_methods_keyboard

    if update.callback_query:
        await update.callback_query.answer("Avval OneID orqali kiring 🔐")
    chat_id = update.effective_chat.id
    bot = update.get_bot()
    await bot.send_message(
        chat_id,
        "🔐 <b>OneID sessiyasi yo'q yoki muddati tugagan.</b>\n"
        "Yangi baho, vazifa va fayllarni yuklash uchun tizimga kiring:",
        parse_mode="HTML",
        reply_markup=await home_keyboard(chat_id),
    )
    await bot.send_message(chat_id, "Kirish usulini tanlang 👇", reply_markup=login_methods_keyboard())


def admin_only(func=None, *, login_required: bool = False):
    """Faqat adminlar uchun handler.

    - Oddiy foydalanuvchi bunday tugmani (masalan eski klaviaturadan) bossa,
      unga muloyim javob va o'z menyusi qaytariladi.
    - ``login_required`` (standart False) — agar True bo'lsa va OneID sessiyasi
      bo'lmasa, login taklif qilinadi. False bo'lsa (default), dars jadvali,
      sozlamalar va bazadagi kesh ma'lumotlari OneID sessiyasi tugaganda ham
      ochilaveradi.
    """
    if func is None:
        return lambda f: admin_only(f, login_required=login_required)

    @wraps(func)
    async def wrapper(update: Update, context: ContextTypes.DEFAULT_TYPE, *args, **kwargs):
        chat = update.effective_chat
        if await is_admin(chat.id if chat else None):
            if login_required and not has_session(await db.get_user(chat.id)):
                await ask_login(update)
                return None
            return await func(update, context, *args, **kwargs)
        from .keyboards import public_menu_keyboard

        user = await db.get_user(chat.id)
        text = (
            "🙂 Bu bo'lim faqat adminlar uchun.\n"
            "Sizda <b>🗓 To'liq grafik</b> va <b>🔔 Xabarnoma</b> mavjud."
        )
        if update.callback_query:
            await update.callback_query.answer("Bu bo'lim faqat adminlar uchun 🙂", show_alert=True)
            return None
        if update.effective_message:
            await update.effective_message.reply_text(
                text,
                parse_mode="HTML",
                reply_markup=public_menu_keyboard(bool(user["notifications_enabled"])),
            )
        return None

    return wrapper


def super_admin_only(func):
    @wraps(func)
    async def wrapper(update: Update, context: ContextTypes.DEFAULT_TYPE, *args, **kwargs):
        chat = update.effective_chat
        if is_super_admin(chat.id if chat else None):
            return await func(update, context, *args, **kwargs)
        if update.callback_query:
            await update.callback_query.answer("Faqat asosiy admin uchun.", show_alert=True)
        elif update.effective_message:
            await update.effective_message.reply_text("Bu amal faqat asosiy admin uchun.")
        return None

    return wrapper


# Eski kod bilan moslik uchun: avval "restricted" butun botni yopar edi,
# endi u admin uchun bo'limlarni anglatadi.
restricted = admin_only
