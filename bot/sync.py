"""Sinxronizatsiya markazi — fon vazifalari ham, tugmalar ham shu yerdan
foydalanadi.

* ``sync_lms`` — admin uchun LMS'dan fanlar/mavzular/NB/vazifalarni oladi,
  bazaga yozadi va o'zgarishlar haqida xabar yuboradi. Har bir chat uchun
  alohida ``asyncio.Lock``: fon vazifasi va tugma bir vaqtda ishlasa ham
  xabarlar ikki marta ketmaydi.
* ``refresh_schedule`` — admin kiritgan ID/PINFL orqali jadvalni oladi,
  keshga yozadi, o'zgarish bo'lsa tegishli foydalanuvchilarga xabar beradi.
* ``schedule_for`` — foydalanuvchi qaysi jadvalni ko'rishi kerakligini
  aniqlaydi (admin — o'zinikini, oddiy foydalanuvchi — asosiy admin
  jadvalini).
"""

from __future__ import annotations

import asyncio
import html
import json
import logging
import time
from datetime import datetime, timezone

from telegram import Bot
from telegram.error import Forbidden, RetryAfter, TelegramError

from . import access, crypto, db, schedule_view, tuit_lms, ui
from .config import LMS_FRESH_SECONDS, SUPER_ADMIN_ID
from .tuit_schedule import fetch_schedule_structured

logger = logging.getLogger(__name__)

_locks: dict[int, asyncio.Lock] = {}
_schedule_locks: dict[int, asyncio.Lock] = {}
_KIND_LABELS = {"amaliy": "🛠 Amaliy", "maruza": "📖 Ma'ruza", "boshqa": "📄 Boshqa"}
# Telegram ~30 xabar/soniya ommaviy limitiga mos.
_send_sem = asyncio.Semaphore(25)


PROFILE_TTL = 6 * 3600  # soniya


def _esc(text: str) -> str:
    return html.escape(text or "", quote=False)


async def safe_send(bot: Bot, chat_id: int, text: str, *, effect: str | None = None, **kwargs) -> bool:
    """Xabar yuboradi; foydalanuvchi botni bloklagan bo'lsa xabarnomani
    o'chirib qo'yadi, flood-limitda kutib qayta urinadi.

    ``effect`` — xabar bilan birga o'ynaydigan animatsiya (``ui.EFFECTS``):
    Telegram uni rad etsa, xabar effektsiz yuboriladi."""
    kwargs.setdefault("parse_mode", "HTML")
    async with _send_sem:
        for _ in range(2):
            try:
                await ui.send(bot, chat_id, text, effect=effect, **kwargs)
                return True
            except RetryAfter as exc:
                await asyncio.sleep(float(exc.retry_after) + 0.5)
            except Forbidden:
                await db.set_notifications(chat_id, False)
                return False
            except TelegramError:
                logger.warning("send_message failed for %s", chat_id, exc_info=True)
                return False
    return False


# ---------------------------------------------------------------- LMS

def is_fresh(user, seconds: int = LMS_FRESH_SECONDS) -> bool:
    raw = user["last_lms_sync"] if user else None
    if not raw:
        return False
    try:
        last = datetime.fromisoformat(raw)
    except ValueError:
        return False
    return (datetime.now(timezone.utc) - last).total_seconds() < seconds


def _deadline_short(iso: str) -> str:
    try:
        return datetime.fromisoformat(iso).strftime("%d.%m %H:%M")
    except (ValueError, TypeError):
        return ""


def _task_message(kind: str, task: dict) -> str:
    payload = json.loads(task.get("payload_json") or "{}")
    head = {
        "new": "🆕 <b>Yangi vazifa yuklandi!</b>",
        "graded": "🎓 <b>Vazifangizga baho qo'yildi!</b>",
        "submitted": "📤 <b>Faylingiz LMS'ga qabul qilindi</b>",
    }[kind]
    card = [
        f"📚 <b>{_esc(task.get('subject', ''))}</b>",
        f"📝 {_esc(task.get('title', ''))}",
        _KIND_LABELS.get(task.get("kind", ""), "📄 Boshqa"),
    ]
    tail = "👉 Batafsil: <b>📄 Mustaqil ishlar</b>"
    if kind == "graded":
        max_grade = payload.get("max_grade")
        card.append(f"⭐ Baho: <b>{_esc(task.get('grade', ''))}{' / ' + _esc(str(max_grade)) if max_grade else ''}</b>")
    elif kind == "submitted":
        tail = "⏳ Endi o'qituvchi bahosini kutamiz."
    else:
        short = _deadline_short(payload.get("deadline_iso", ""))
        if short:
            card.append(f"⏰ Muddat: <b>{short}</b>")
    return "\n".join([head, "", ui.quote(card), tail])


# Xabarnoma turi -> animatsion effekt.
_TASK_EFFECTS = {"new": "fire", "graded": "party", "submitted": "like"}


async def sync_lms(bot: Bot, chat_id: int, *, notify: bool = True, only_if_stale: bool = False,
                   semester_id: str | None = None, use_selected: bool = True) -> str:
    """Natija: "ok" | "fresh" | "nosession" | "expired" | "error"."""
    lock = _locks.setdefault(chat_id, asyncio.Lock())
    async with lock:
        user = await db.get_user(chat_id)
        if only_if_stale and is_fresh(user):
            return "fresh"
        if not user["session_valid"] or not user["session_enc"]:
            return "nosession"
        storage_state = crypto.decrypt_json_for(chat_id, user["session_enc"])
        if storage_state is None:
            return "nosession"
        semester = user["selected_semester_id"] if use_selected else semester_id
        try:
            data, fresh_state = await tuit_lms.collect_lms_data(storage_state, semester)
        except Exception:
            logger.exception("LMS sync failed for chat_id=%s", chat_id)
            return "error"

        if not data.get("authenticated"):
            # Sessiya tugayotgan bo'lishi mumkin — OneID / LMS orqali refresh qilib ko'ramiz
            logger.info("Session unauthenticated for %s, trying refresh_session...", chat_id)
            try:
                refreshed, ref_state = await tuit_lms.refresh_session(storage_state)
                if refreshed and ref_state:
                    data, fresh_state = await tuit_lms.collect_lms_data(ref_state, semester)
            except Exception:
                logger.warning("Session refresh attempt failed for %s", chat_id, exc_info=True)

        if not data.get("authenticated"):
            await db.invalidate_session(chat_id)
            return "expired"

        await db.save_session(chat_id, crypto.encrypt_json_for(chat_id, fresh_state))
        await db.replace_subjects(chat_id, tuit_lms.extract_subjects(data))
        await db.replace_topics(chat_id, tuit_lms.extract_topics(data))
        new_nb = await db.upsert_nb_items(
            chat_id, tuit_lms.extract_nb_items(data), prune=bool(data.get("attendance_ok"))
        )
        tasks, ok_courses = tuit_lms.extract_tasks(data)
        changes = await db.upsert_tasks(chat_id, tasks, ok_courses)
        await db.set_last_lms_sync(chat_id)

        # Talaba profil ma'lumotlarini yangilash (sessiya ishlab tursa)
        # (sahifa og'ir — har sinxronda emas, PROFILE_TTL da bir marta olinadi)
        try:
            cached = await db.get_student_info(chat_id)
            stale = (
                not cached or "study_plan" not in cached
                or time.time() - float(cached.get("fetched_at") or 0) > PROFILE_TTL
            )
            if stale:
                profile = await tuit_lms.fetch_student_profile(fresh_state)
                if profile.get("ok") and profile.get("name"):
                    profile["fetched_at"] = time.time()
                    await db.save_student_info(chat_id, json.dumps(profile, ensure_ascii=False))
        except Exception:
            logger.warning("Student profile fetch failed for chat_id=%s", chat_id)

        if not notify or not user["notifications_enabled"]:
            return "ok"
        if not changes["initial"]:
            for kind in ("new", "graded", "submitted"):
                for task in changes[kind][:10]:
                    await safe_send(bot, chat_id, _task_message(kind, task), effect=_TASK_EFFECTS[kind])
        for item in new_nb[:10]:
            payload = json.loads(item.get("payload_json") or "{}")
            await safe_send(
                bot, chat_id,
                "⚠️ <b>Yangi NB qo'yildi</b>\n\n"
                + ui.quote([
                    f"📚 <b>{_esc(item.get('subject', ''))}</b>",
                    f"📅 {_esc(str(payload.get('date', '')))} · mavzu №{_esc(str(payload.get('theme_number', '')))}",
                ])
                + "\n👉 Batafsil: <b>📝 NB larim</b>",
                effect="dislike",
            )
        return "ok"


# ---------------------------------------------------------------- jadval

def _has_creds(user) -> bool:
    return bool(user and user["passport_enc"] and user["pin_enc"])


async def schedule_source_id() -> int | None:
    """Oddiy foydalanuvchilar ko'radigan jadval manbai: asosiy admin
    (ID/PINFL kiritgan bo'lsa), aks holda ID/PINFL kiritgan birinchi admin."""
    main = await db.get_user(SUPER_ADMIN_ID)
    if _has_creds(main):
        return SUPER_ADMIN_ID
    for admin_id in sorted(await access.admin_set()):
        if _has_creds(await db.get_user(admin_id)):
            return admin_id
    return None


async def schedule_owner_for(user, admins: set[int], source_id: int | None) -> int | None:
    if user["chat_id"] in admins and _has_creds(user):
        return user["chat_id"]
    return source_id


async def schedule_for(chat_id: int) -> list[dict]:
    user = await db.get_user(chat_id)
    owner = await schedule_owner_for(user, await access.admin_set(), await schedule_source_id())
    if owner is None:
        return []
    cache = await db.get_schedule_cache(owner)
    if cache is None:
        events = await refresh_schedule(None, owner, notify=False) or []
    else:
        events = cache["events"]
    return schedule_view.with_teachers(events, await teachers_for(owner, chat_id))


async def teachers_for(owner_id: int, chat_id: int | None = None) -> dict[str, str]:
    """Guruh kodi -> o'qituvchi FIO. Avval jadval egasining LMS fanlaridan,
    topilmasa foydalanuvchining o'z fanlaridan, so'ng boshqa adminlardan."""
    candidates = [owner_id]
    if chat_id is not None:
        candidates.append(chat_id)
    candidates += sorted(await access.admin_set())
    seen = set()
    for cid in candidates:
        if cid in seen:
            continue
        seen.add(cid)
        tmap = schedule_view.teacher_map(await db.get_subjects(cid))
        if tmap:
            return tmap
    return {}


async def parity_flip() -> bool:
    return (await db.get_setting("week_parity_flip", "0")) == "1"


async def refresh_schedule(bot: Bot | None, owner_id: int, notify: bool = True) -> list[dict] | None:
    """Jadvalni TUIT'dan qayta oladi. Muvaffaqiyatli bo'lsa voqealar
    ro'yxati, aks holda None (eski kesh saqlanib qoladi)."""
    lock = _schedule_locks.setdefault(owner_id, asyncio.Lock())
    async with lock:
        user = await db.get_user(owner_id)
        if not _has_creds(user):
            return None
        passport = crypto.decrypt_for(owner_id, user["passport_enc"])
        pin = crypto.decrypt_for(owner_id, user["pin_enc"])
        if not passport or not pin:
            return None
        try:
            result = await asyncio.to_thread(fetch_schedule_structured, passport, pin)
        except Exception:
            logger.exception("Schedule fetch failed for owner=%s", owner_id)
            return None
        if result.get("mode") not in ("dated", "weekly") or not result.get("events"):
            return None

        events = result["events"]
        old = await db.get_schedule_cache(owner_id)
        fp = schedule_view.fingerprint(events)
        await db.save_schedule_cache(owner_id, events, fp)

        if bot and notify and old and old["fingerprint"] != fp:
            added, removed = schedule_view.diff(old["events"], events)
            if added or removed:
                await _notify_schedule_change(bot, owner_id, schedule_view.format_change(added, removed))
        return events


async def _notify_schedule_change(bot: Bot, owner_id: int, text: str) -> None:
    admins = await access.admin_set()
    source = await schedule_source_id()
    users = await db.all_users()
    targets = []
    for u in users:
        if not u["notifications_enabled"]:
            continue
        if await schedule_owner_for(u, admins, source) == owner_id:
            targets.append(u["chat_id"])
    await asyncio.gather(*(safe_send(bot, cid, text, effect="like") for cid in targets), return_exceptions=True)
