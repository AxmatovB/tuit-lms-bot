"""Fon vazifalari (JobQueue).

- ``notify_job`` (har daqiqa) — xabarnoma yoqilgan HAR BIR foydalanuvchi uchun:
    * darsdan oldin eslatma (oddiy: 1 soat; admin: o'zi sozlagan daqiqa),
    * ertalabki bugungi darslar (oddiy: 06:00; admin: o'zi sozlagan vaqt),
    * kechqurun (20:00) ertangi darslar — "tayyorlanib oling".
  Jadval bazadagi keshdan o'qiladi (tarmoqqa chiqilmaydi), egasi bo'yicha
  bir marta yuklanadi. Takroriy xabarlar ``sent_notifications`` /
  ``last_*_sent`` orqali oldi olinadi.
- ``schedule_refresh_job`` — ID/PINFL kiritgan adminlar jadvalini qayta
  oladi; o'zgarish bo'lsa tegishli foydalanuvchilarga xabar beradi.
- ``lms_sync_job`` — adminlar uchun LMS (vazifa/NB/baho) sinxronizatsiyasi
  (standart har 2 daqiqa) — yangi vazifa/baho deyarli darhol keladi va
  sessiya "band" turadi.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, time as dtime, timedelta, timezone

from telegram.ext import ContextTypes

from . import access, browser_pool, crypto, db, schedule_view, stickers, tuit_lms
from .config import (
    LMS_SYNC_SECONDS,
    MORNING_LATEST_HOUR,
    PUBLIC_BEFORE_MINUTES,
    PUBLIC_EVENING_TIME,
    PUBLIC_MORNING_TIME,
    SCHEDULE_CONCURRENCY,
    SCHEDULE_REFRESH_SECONDS,
    SYNC_CONCURRENCY,
    TIMEZONE,
)
from .keyboards import login_prompt_keyboard
from .sync import (
    _has_creds,
    parity_flip,
    refresh_schedule,
    safe_send,
    schedule_owner_for,
    schedule_source_id,
    sync_lms,
    teachers_for,
)

logger = logging.getLogger(__name__)


def _event_dt(day, e: dict) -> datetime | None:
    try:
        t = datetime.strptime(e.get("time") or "", "%H:%M").time()
    except ValueError:
        return None
    return datetime.combine(day, t, tzinfo=TIMEZONE)


async def _notify_user(context, user, events: list[dict], is_admin: bool, now: datetime, flip: bool) -> None:
    chat_id = user["chat_id"]
    bot = context.bot
    today = now.date()
    tomorrow = today + timedelta(days=1)
    try:
        today_events = schedule_view.events_for_date(events, today, flip)

        # 1) Ertalabki xabar
        if is_admin:
            morning = dtime(user["daily_notify_hour"], user["daily_notify_minute"])
        else:
            morning = dtime(*PUBLIC_MORNING_TIME)
        today_str = today.isoformat()
        if (user["last_daily_sent"] != today_str and morning <= now.time()
                and now.hour < MORNING_LATEST_HOUR):
            await db.set_last_daily_sent(chat_id, today_str)
            if today_events:
                await stickers.send(bot, chat_id, "morning")
                await safe_send(bot, chat_id, schedule_view.format_morning(today_events, today), effect="heart")

        # 2) Darsdan oldin eslatma
        before = (user["before_class_minutes"] or 0) if is_admin else PUBLIC_BEFORE_MINUTES
        if before:
            for e in today_events:
                start = _event_dt(today, e)
                if start is None:
                    continue
                minutes_left = (start - now).total_seconds() / 60
                if 0 < minutes_left <= before:
                    key = f"rem:{today.isoformat()}:{e.get('time')}:{e.get('subject')}"
                    if await db.mark_sent_once(chat_id, key):
                        await safe_send(
                            bot, chat_id, schedule_view.format_reminder(e, round(minutes_left)), effect="fire"
                        )

        # 3) Kechqurun — ertangi darslar
        evening = dtime(*PUBLIC_EVENING_TIME)
        if user["last_evening_sent"] != today_str and evening <= now.time() and now.hour < 23:
            await db.set_last_evening_sent(chat_id, today_str)
            tomorrow_events = schedule_view.events_for_date(events, tomorrow, flip)
            if tomorrow_events:
                await safe_send(bot, chat_id, schedule_view.format_evening(tomorrow_events, tomorrow))
    except Exception:
        logger.exception("Notification failed for chat_id=%s", chat_id)


async def notify_job(context: ContextTypes.DEFAULT_TYPE) -> None:
    now = datetime.now(TIMEZONE)
    users = [u for u in await db.all_users() if u["notifications_enabled"]]
    if not users:
        return
    admins = await access.admin_set()
    source = await schedule_source_id()
    flip = await parity_flip()
    cache: dict[int, list[dict]] = {}
    jobs = []
    for u in users:
        owner = await schedule_owner_for(u, admins, source)
        if owner is None:
            continue
        if owner not in cache:
            c = await db.get_schedule_cache(owner)
            events = c["events"] if c else []
            if events:
                events = schedule_view.with_teachers(events, await teachers_for(owner))
            cache[owner] = events
        if cache[owner]:
            jobs.append(_notify_user(context, u, cache[owner], u["chat_id"] in admins, now, flip))
    await asyncio.gather(*jobs, return_exceptions=True)


async def _bounded(sem: asyncio.Semaphore, coro) -> None:
    async with sem:
        await coro


async def schedule_refresh_job(context: ContextTypes.DEFAULT_TYPE) -> None:
    # SCHEDULE_CONCURRENCY — TUIT'ga bir vaqtda ketadigan jadval so'rovlari chegarasi.
    sem = asyncio.Semaphore(max(1, SCHEDULE_CONCURRENCY))
    owners = []
    for admin_id in sorted(await access.admin_set()):
        if _has_creds(await db.get_user(admin_id)):
            owners.append(admin_id)
    await asyncio.gather(
        *(_bounded(sem, refresh_schedule(context.bot, oid, notify=True)) for oid in owners),
        return_exceptions=True,
    )


async def _sync_admin(context, admin_id: int) -> None:
    status = await sync_lms(context.bot, admin_id, notify=True, only_if_stale=True)
    if status == "expired":
        user = await db.get_user(admin_id)
        if user["notifications_enabled"]:
            await safe_send(
                context.bot, admin_id,
                "⚠️ <b>TUIT sessiyasi muddati (12 soat) tugadi.</b>\n\n"
                "<blockquote>📦 Mavjud fan va vazifalaringiz bazada saqlanib qolgan — "
                "ularni menyudan ko'rishingiz mumkin.</blockquote>\n"
                "Yangi baho va vazifalarni olishda davom etish uchun OneID orqali qayta kiring 👇",
                reply_markup=login_prompt_keyboard(),
            )


async def lms_sync_job(context: ContextTypes.DEFAULT_TYPE) -> None:
    users = await db.all_users_with_valid_session()
    admins = await access.admin_set()
    # SYNC_CONCURRENCY — bir vaqtda ochiladigan brauzer context'lari chegarasi
    # (ko'p admin bo'lsa ham Chromium RAM'ni to'ldirib yubormasin).
    sem = asyncio.Semaphore(max(1, SYNC_CONCURRENCY))
    await asyncio.gather(
        *(_bounded(sem, _sync_admin(context, u["chat_id"])) for u in users if u["chat_id"] in admins),
        return_exceptions=True,
    )


async def session_refresh_job(context: ContextTypes.DEFAULT_TYPE) -> None:
    """Har 30 daqiqada adminlarning LMS sessiyasini yangilab (refresh), cookie muddatini uzaytiradi."""
    users = await db.all_users_with_valid_session()
    admins = await access.admin_set()
    for u in users:
        chat_id = u["chat_id"]
        if chat_id not in admins or not u["session_enc"]:
            continue
        try:
            storage_state = crypto.decrypt_json_for(chat_id, u["session_enc"])
            if storage_state:
                ok, fresh = await tuit_lms.refresh_session(storage_state)
                if ok and fresh:
                    await db.save_session(chat_id, crypto.encrypt_json_for(chat_id, fresh))
                    logger.info("Session proactively refreshed for chat_id=%s", chat_id)
        except Exception:
            logger.warning("Periodic session refresh failed for %s", chat_id, exc_info=True)


async def _housekeeping(context: ContextTypes.DEFAULT_TYPE) -> None:
    cutoff = (datetime.now(timezone.utc) - timedelta(days=3)).isoformat()
    await db.prune_sent_notifications(cutoff)


async def _browser_pool_idle_check(context: ContextTypes.DEFAULT_TYPE) -> None:
    await browser_pool.close_if_idle()


def schedule_jobs(app) -> None:
    jq = app.job_queue
    jq.run_repeating(notify_job, interval=60, first=10)
    jq.run_repeating(schedule_refresh_job, interval=SCHEDULE_REFRESH_SECONDS, first=20)
    # LMS_SYNC_SECONDS dan biroz kichik "fresh" chegara: har tsiklda albatta yangilanadi.
    jq.run_repeating(lms_sync_job, interval=LMS_SYNC_SECONDS, first=40)
    jq.run_repeating(session_refresh_job, interval=30 * 60, first=90)
    jq.run_repeating(_housekeeping, interval=6 * 60 * 60, first=300)
    jq.run_repeating(_browser_pool_idle_check, interval=120, first=120)
