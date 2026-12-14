from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.error import BadRequest
from telegram.ext import CallbackQueryHandler, ContextTypes, MessageHandler

from .. import db, schedule_view, stickers, sync, ui
from ..access import admin_only
from ..config import TIMEZONE
from ..keyboards import (
    BTN_FULL_SCHEDULE,
    BTN_SCHEDULE,
    exact_filter,
    schedule_range_keyboard,
    week_nav_keyboard,
)
from .common import require_credentials

# Oddiy foydalanuvchi 🔄 bossa, jadval TUIT'dan ko'pi bilan shu oraliqda
# bir marta qayta olinadi (ko'p foydalanuvchi TUIT'ni "bombardimon" qilmasin).
_PUBLIC_REFRESH_MIN_SECONDS = 5 * 60


def _today() -> date:
    return datetime.now(TIMEZONE).date()


def _monday(d: date) -> date:
    return d - timedelta(days=d.weekday())


async def _safe_edit(query, text: str, markup) -> None:
    try:
        await query.edit_message_text(text, parse_mode="HTML", reply_markup=markup)
    except BadRequest as exc:
        if "not modified" not in str(exc).lower():
            raise


def _render(events: list[dict], kind: str, flip: bool) -> str:
    today = _today()
    if kind in ("today", "tomorrow"):
        d = today if kind == "today" else today + timedelta(days=1)
        day_events = schedule_view.events_for_date(events, d, flip)
        title = "📆 <b>Bugungi darslar</b>" if kind == "today" else "🌙 <b>Ertangi darslar</b>"
        label = schedule_view.week_label(events, d, flip)
        sub = f"<i>{len(day_events)} ta dars{' · ' + label if label else ''}</i>"
        return f"{title}\n{sub}\n\n" + schedule_view.format_day(d, day_events, today, spacious=True)
    start = _monday(today) + timedelta(days=7 if kind == "next" else 0)
    return schedule_view.format_week(events, start, today, flip)


def _admin_keyboard(events: list[dict], active: str | None = None) -> InlineKeyboardMarkup:
    rows = list(schedule_range_keyboard(active).inline_keyboard)
    if schedule_view.has_parity(events) and schedule_view.is_template_style(events):
        rows.append([InlineKeyboardButton("🔁 Toq/Juft haftani almashtirish", callback_data="sched:flip")])
    return InlineKeyboardMarkup(rows)


# ---------------------------------------------------------------- admin

_RANGE_TOASTS = {
    "today": "📆 Bugungi darslar",
    "tomorrow": "🌙 Ertangi darslar",
    "week": "🗓 Shu hafta",
    "next": "▶️ Keyingi hafta",
}

@admin_only
async def open_schedule(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat_id = update.effective_chat.id
    if await require_credentials(update, chat_id) is None:
        return
    await stickers.send(context.bot, chat_id, "schedule")
    loader = await ui.Loader(
        context.bot, chat_id, "TUIT'dan jadval olinmoqda",
        hints=("TUIT bilan bog'lanilmoqda…", "Darslar o'qilmoqda…", "Deyarli tayyor…"),
    ).start()
    try:
        events = await sync.refresh_schedule(context.bot, chat_id, notify=True)
        if events is None:
            cache = await db.get_schedule_cache(chat_id)
            events = cache["events"] if cache else []
    except Exception:
        await loader.close()
        raise
    if not events:
        await loader.done(
            "😕 <b>TUIT jadval qaytarmadi.</b>\n"
            "<i>ID/PINFL to'g'riligini tekshiring yoki birozdan keyin urinib ko'ring.</i>"
        )
        return
    events = schedule_view.with_teachers(events, await sync.teachers_for(chat_id, chat_id))
    flip = await sync.parity_flip()
    context.user_data["sched_kind"] = "today"
    await db.log_activity(chat_id, "schedule_open")
    await loader.done(_render(events, "today", flip), reply_markup=_admin_keyboard(events, "today"))


@admin_only
async def schedule_range_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    chat_id = query.message.chat.id
    kind = query.data.split(":", 1)[1]
    if kind == "flip":
        new = "0" if await sync.parity_flip() else "1"
        await db.set_setting("week_parity_flip", new)
        await query.answer("🔁 Toq/Juft almashtirildi — hamma uchun", show_alert=False)
        kind = context.user_data.get("sched_kind", "week")
    else:
        await query.answer(_RANGE_TOASTS.get(kind))
        context.user_data["sched_kind"] = kind

    cache = await db.get_schedule_cache(chat_id)
    events = cache["events"] if cache else []
    if not events:
        events = await sync.refresh_schedule(context.bot, chat_id) or []
    events = schedule_view.with_teachers(events, await sync.teachers_for(chat_id, chat_id))
    flip = await sync.parity_flip()
    await db.log_activity(chat_id, f"schedule_{kind}")
    await _safe_edit(query, _render(events, kind, flip), _admin_keyboard(events, kind))


# ---------------------------------------------------------------- oddiy foydalanuvchi

_NO_SCHEDULE = (
    "🗓 <b>Jadval hali tayyor emas</b>\n\n"
    "<blockquote>Admin jadvalni ulashi bilanoq bu yerda ko'rinadi va eslatmalar kela boshlaydi 🙌</blockquote>"
)


def _default_offset() -> int:
    return 1 if _today().weekday() == 6 else 0  # yakshanba — keyingi haftani ko'rsatamiz


async def _public_week_text(chat_id: int, offset: int) -> tuple[str, bool]:
    events = await sync.schedule_for(chat_id)
    if not events:
        return _NO_SCHEDULE, False
    flip = await sync.parity_flip()
    start = _monday(_today()) + timedelta(days=7 * offset)
    return schedule_view.format_week(events, start, _today(), flip), True


async def open_full_schedule(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat_id = update.effective_chat.id
    await stickers.send(context.bot, chat_id, "schedule")
    offset = _default_offset()
    text, ok = await _public_week_text(chat_id, offset)
    await db.log_activity(chat_id, "full_schedule")
    await update.effective_message.reply_text(
        text, parse_mode="HTML", reply_markup=week_nav_keyboard(offset) if ok else None
    )


async def week_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    chat_id = query.message.chat.id
    parts = query.data.split(":")
    offset = int(parts[1]) if parts[1].lstrip("-").isdigit() else 0
    if len(parts) > 2 and parts[2] == "r":
        source = await sync.schedule_source_id()
        cache = await db.get_schedule_cache(source) if source else None
        stale = True
        if cache:
            try:
                age = datetime.now(timezone.utc) - datetime.fromisoformat(cache["updated_at"])
                stale = age.total_seconds() > _PUBLIC_REFRESH_MIN_SECONDS
            except ValueError:
                pass
        if source and stale:
            await query.answer("⏳ Yangilanmoqda...")
            await sync.refresh_schedule(context.bot, source, notify=True)
        else:
            await query.answer("✅ Jadval allaqachon yangi")
    else:
        await query.answer("▶️ Keyingi hafta" if offset > 0 else "◀️ Joriy hafta")
    text, ok = await _public_week_text(chat_id, offset)
    await _safe_edit(query, text, week_nav_keyboard(offset) if ok else None)


schedule_menu_handler = MessageHandler(exact_filter(BTN_SCHEDULE), open_schedule)
schedule_callback_handler = CallbackQueryHandler(schedule_range_callback, pattern="^sched:")
full_schedule_handler = MessageHandler(exact_filter(BTN_FULL_SCHEDULE), open_full_schedule)
week_callback_handler = CallbackQueryHandler(week_callback, pattern=r"^week:")
