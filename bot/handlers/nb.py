"""📝 NB larim — NB soni va tahlil.

Har fan uchun chegara = mavzular (ma'ruza + amaliyot) sonining 25% i
(yaxlitlangan). Chegaraga YETISH = fandan yiqilish, shuning uchun xavfsiz
olish mumkin bo'lgan maksimum = chegara − 1.
"""

from __future__ import annotations

import html
import json

from telegram import Update
from telegram.ext import CallbackQueryHandler, ContextTypes, MessageHandler

from .. import db, stickers, ui
from ..access import admin_only
from ..keyboards import BTN_NB, back_keyboard, exact_filter, subjects_keyboard
from .common import fresh_sync

LIMIT_RATIO = 0.25


def _esc(text) -> str:
    return html.escape(html.unescape(str(text or "")), quote=False)


async def _stats(chat_id: int) -> tuple[list, dict[str, dict]]:
    """(fanlar, course_id -> {count, limit, allowed, left, icon})."""
    subjects = await db.get_subjects(chat_id)
    nb_rows = await db.get_nb_items(chat_id)
    by_subject: dict[str, int] = {}
    for row in nb_rows:
        by_subject[row["subject"]] = by_subject.get(row["subject"], 0) + 1
    stats = {}
    for s in subjects:
        topics = len(await db.get_topics(chat_id, s["course_id"]))
        count = by_subject.get(s["subject"], 0)
        limit = round(topics * LIMIT_RATIO) if topics else 0
        allowed = max(limit - 1, 0)
        left = allowed - count
        if not limit:
            icon = "⚪"
        elif count >= limit:
            icon = "🔴"
        elif left <= 1:
            icon = "🟠"
        else:
            icon = "🟢"
        stats[s["course_id"]] = {
            "count": count, "limit": limit, "allowed": allowed, "left": left, "icon": icon, "topics": topics,
        }
    return subjects, stats


async def _subjects_view(chat_id: int):
    subjects, stats = await _stats(chat_id)
    if not subjects:
        return None
    counts = {}
    for cid, st in stats.items():
        counts[cid] = f"· {st['icon']} {st['count']}/{st['allowed']}" if st["limit"] else f"· {st['count']}"
    total = sum(st["count"] for st in stats.values())
    danger = [s["subject"] for s in subjects if stats[s["course_id"]]["icon"] in ("🔴", "🟠")]

    lines = ["📝 <b>NB larim</b>", f"<i>Jami: <b>{total}</b> ta NB · {len(subjects)} ta fan</i>", ""]
    if total == 0:
        lines += [ui.quote("🌟 <b>Zo'r!</b> Hozircha birorta ham NB yo'q."), ""]
    if danger:
        lines += ["⚠️ <b>Diqqat talab qiladigan fanlar:</b>", ui.quote(f"❗ {_esc(n)}" for n in danger), ""]
    lines += [
        ui.quote([
            "<i>Tugmada: olingan / ruxsat etilgan NB</i>",
            "🟢 xavfsiz · 🟠 oxirgi imkoniyat · 🔴 chegara",
        ]),
        "",
        "👇 <i>Fanni tanlang:</i>",
    ]
    styles = {cid: "danger" for cid, st in stats.items() if st["icon"] == "🔴"}
    return "\n".join(lines), subjects_keyboard(subjects, "nb", counts, styles)


@admin_only
async def open_nb(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat_id = update.effective_chat.id
    if not await fresh_sync(update, context, chat_id):
        return
    view = await _subjects_view(chat_id)
    if view is None:
        await update.effective_message.reply_text("📭 Fanlar topilmadi.")
        return
    await db.log_activity(chat_id, "nb_view")
    await stickers.send(context.bot, chat_id, "nb")
    await update.effective_message.reply_text(view[0], parse_mode="HTML", reply_markup=view[1])


def _status_line(st: dict) -> list[str]:
    if not st["limit"]:
        return [f"NB: <b>{st['count']}</b> ta", "<i>Mavzular soni noma'lum — chegarani hisoblab bo'lmadi.</i>"]
    lines = [
        f"{st['icon']} NB: <b>{st['count']}</b> ta  ·  ruxsat: <b>{st['allowed']}</b> ta",
        f"<code>{ui.bar(st['count'], st['limit'])}</code>  {st['count']} / {st['limit']}",
        f"📏 Chegara: {st['limit']} ta NB <i>(mavzular {st['topics']} × 25%)</i>",
    ]
    if st["count"] >= st["limit"]:
        lines.append("🔴 <b>Chegaraga yetildi — fandan yiqilish xavfi!</b> Dekanat bilan bog'laning.")
    elif st["left"] <= 0:
        lines.append("🟠 <b>Boshqa NB olish mumkin emas</b> — keyingisi chegaraga yetkazadi!")
    elif st["left"] == 1:
        lines.append("🟠 Yana faqat <b>1 ta</b> NB olish mumkin — ehtiyot bo'ling!")
    else:
        lines.append(f"🟢 Yana <b>{st['left']} ta</b> NB olish mumkin.")
    return lines


@admin_only
async def nb_subject_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer("📝 NB tahlili ochilmoqda…")
    chat_id = query.message.chat.id
    course_id = query.data.split(":", 1)[1]
    subjects, stats = await _stats(chat_id)
    subject = next((s["subject"] for s in subjects if s["course_id"] == course_id), "")
    st = stats.get(course_id, {"count": 0, "limit": 0, "allowed": 0, "left": 0, "icon": "⚪", "topics": 0})

    lines = [f"📝 <b>{_esc(subject) or 'Fan'}</b>", "", ui.quote(_status_line(st))]
    rows = await db.get_nb_items(chat_id, subject) if subject else []
    if rows:
        payloads = sorted(
            (json.loads(r["payload_json"] or "{}") for r in rows),
            key=lambda p: "-".join(reversed(str(p.get("date", "")).split("-"))),
        )
        lines += ["", f"📋 <b>Qoldirilgan darslar ({len(payloads)} ta):</b>"]
        missed: list[str] = []
        for i, p in enumerate(payloads[:40], 1):
            kind = html.unescape(str(p.get("type", ""))).casefold()
            kind_icon = "📖" if ("ma" in kind or "лек" in kind) else "🛠"
            theme = _esc(p.get("calendar", "")) or "—"
            missed.append(
                f"<b>{i}.</b> 📅 <code>{_esc(p.get('date', ''))}</code> {kind_icon} №{_esc(p.get('theme_number', ''))}"
            )
            missed.append(f"<i>{_esc(html.unescape(theme)[:90])}</i>")
        # Uzun ro'yxat yig'iladigan kartochkada — bosilganda to'liq ochiladi.
        lines.append(ui.quote(missed, expandable=len(payloads) > 5))
    else:
        lines += ["", ui.quote("✅ Bu fandan NB yo'q. Barakalla! 🌟")]
    await query.edit_message_text("\n".join(lines), parse_mode="HTML", reply_markup=back_keyboard("nb:back"))


@admin_only
async def nb_back_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()
    view = await _subjects_view(query.message.chat.id)
    if view:
        await query.edit_message_text(view[0], parse_mode="HTML", reply_markup=view[1])


nb_menu_handler = MessageHandler(exact_filter(BTN_NB), open_nb)
nb_subject_handler = CallbackQueryHandler(nb_subject_callback, pattern=r"^nb:(?!back$)")
nb_back_handler = CallbackQueryHandler(nb_back_callback, pattern="^nb:back$")
