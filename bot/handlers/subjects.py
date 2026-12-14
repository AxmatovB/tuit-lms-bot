from __future__ import annotations

import html
import json
from io import BytesIO

from telegram import Update
from telegram.constants import ChatAction
from telegram.ext import CallbackQueryHandler, ContextTypes, MessageHandler

from .. import crypto, db, stickers, tuit_lms, ui
from ..access import admin_only
from ..keyboards import (
    BTN_SUBJECTS,
    exact_filter,
    login_prompt_keyboard,
    resources_keyboard,
    subjects_numbered_keyboard,
    topics_keyboard,
)
from .common import fresh_sync

_KIND_LABELS = {"lecture": "Ma'ruza", "practice": "Amaliyot", "lab": "Amaliyot"}


def _esc(text) -> str:
    # TUIT ba'zi nomlarni HTML-entity bilan beradi (masalan "Ma&#039;ruf")
    return html.escape(html.unescape(str(text or "")), quote=False)


async def _credits(chat_id: int, subjects: list) -> dict[str, int]:
    """Fan nomi -> kredit (LMS "O'quv reja"sidan; topilmasa bo'sh)."""
    info = await db.get_student_info(chat_id)
    plan = info.get("study_plan") if info else None
    return tuit_lms.subject_credits([s["subject"] for s in subjects], plan)


def _build_subjects_text(subjects: list, credits: dict[str, int]) -> str:
    head = f"<i>Jami: {len(subjects)} ta fan"
    if subjects and all(s["subject"] in credits for s in subjects):
        head += f"  ·  📐 {sum(credits[s['subject']] for s in subjects)} kredit"
    total_nb = sum(int(s["attendance_summary"] or 0) for s in subjects)
    head += f"  ·  📊 {total_nb} NB</i>"

    lines = ["📚 <b>Mening fanlarim</b>", head, "━━━━━━━━━━━━━━━━━━━━"]
    for i, s in enumerate(subjects, 1):
        cr = credits.get(s["subject"])
        title = f"<b>{i}. {_esc(s['subject'])}</b>"
        if cr is not None:
            title += f"  ·  📐 {cr} kredit"
        lines.append(title)

        pairs = tuit_lms.split_stream_groups(s["streams"], s["teachers"])
        if pairs:
            for pair in pairs:
                label = "📖 <b>Ma'ruza:</b>" if pair["kind"] == "maruza" else "🛠 <b>Amaliy:</b>"
                lines.append(f"   {label} {_esc(pair['teacher']) or '—'} (<code>{_esc(pair['code'])}</code>)")
        else:
            if s["teachers"]:
                lines.append(f"   👨‍🏫 <b>O'qituvchi:</b> {_esc(s['teachers'])}")
            if s["streams"]:
                lines.append(f"   👥 <b>Guruh:</b> <code>{_esc(s['streams'])}</code>")
        lines.append(f"   📊 <b>Davomat:</b> {int(s['attendance_summary'] or 0)} ta NB")
        lines.append("")

    lines.append("👇 <i>Fanni ochish uchun raqamini bosing:</i>")
    return "\n".join(lines)


@admin_only
async def open_subjects(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat_id = update.effective_chat.id
    if not await fresh_sync(update, context, chat_id):
        return

    subjects = await db.run(db.get_subjects, chat_id)
    if not subjects:
        await update.effective_message.reply_text("Fanlar topilmadi.")
        return

    await db.run(db.log_activity, chat_id, "subjects_view")
    await stickers.send(context.bot, chat_id, "subjects")

    text = _build_subjects_text(subjects, await _credits(chat_id, subjects))
    await update.effective_message.reply_text(
        text,
        parse_mode="HTML",
        reply_markup=subjects_numbered_keyboard(subjects, "subj", cols=5),
    )


def _subject_summary(subject_row) -> list[str]:
    esc = _esc
    lines = [f"📚 <b>{esc(subject_row['subject'])}</b>", "━━━━━━━━━━━━━━━━━━━━"]
    pairs = tuit_lms.split_stream_groups(subject_row["streams"], subject_row["teachers"])
    if pairs:
        for pair in pairs:
            if pair["kind"] == "maruza":
                lines.append(f"📖 <b>Ma'ruza:</b> {esc(pair['teacher']) or '—'}")
                lines.append(f"   👥 Guruh: <code>{esc(pair['code'])}</code>")
            else:
                lines.append(f"🛠 <b>Amaliyot:</b> {esc(pair['teacher']) or '—'}")
                lines.append(f"   👥 Guruh: <code>{esc(pair['code'])}</code>")
    else:
        lines.append(f"👨‍🏫 <b>O'qituvchi:</b> {esc(subject_row['teachers']) or '—'}")
        lines.append(f"👥 <b>Guruh:</b> <code>{esc(subject_row['streams']) or '—'}</code>")
    lines.append(f"\n📊 <b>Davomat:</b> <b>{subject_row['attendance_summary']} NB</b>")
    return lines


@admin_only
async def subject_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    payload = query.data.split(":", 1)[1]
    await query.answer("⬅️ Fanlar ro'yxati" if payload == "list" else "📚 Fan ochilmoqda…")
    chat_id = query.message.chat.id

    subjects = await db.run(db.get_subjects, chat_id)

    if payload == "list":
        text = _build_subjects_text(subjects, await _credits(chat_id, subjects))
        await query.edit_message_text(
            text,
            parse_mode="HTML",
            reply_markup=subjects_numbered_keyboard(subjects, "subj", cols=5),
        )
        return

    course_id = payload
    subject_row = next((s for s in subjects if s["course_id"] == course_id), None)
    if subject_row is None:
        await query.edit_message_text("Fan topilmadi.")
        return

    topics = await db.run(db.get_topics, chat_id, course_id)
    lines = _subject_summary(subject_row)
    lines.append(f"\n📑 <b>Mavzular soni:</b> {len(topics)} ta")

    topic_dicts = [
        {
            "position": t["position"],
            "number": t["number"],
            "title": t["title"],
            "resource_count": len(json.loads(t["resources_json"] or "[]")),
        }
        for t in topics
    ]
    await query.edit_message_text(
        "\n".join(lines),
        parse_mode="HTML",
        reply_markup=topics_keyboard(topic_dicts, course_id),
    )


@admin_only
async def topic_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer("📑 Mavzu ochilmoqda…")
    chat_id = query.message.chat.id
    _, course_id, position_text = query.data.split(":", 2)
    position = int(position_text)

    topic = await db.run(db.get_topic, chat_id, course_id, position)
    if topic is None:
        await query.edit_message_text("Mavzu topilmadi.")
        return

    kind_label = _KIND_LABELS.get(topic["kind"], topic["kind"] or "Mavzu")
    resources = json.loads(topic["resources_json"] or "[]")

    lines = [
        f"📑 <b>{_esc(topic['title'] or 'Mavzu')}</b>",
        "",
        ui.quote([
            f"🏷 Turi: <b>{_esc(kind_label)}</b>  ·  №{_esc(topic['number'] or '—')}",
            f"📅 Sana: {_esc(topic['date_text'] or '—')}",
        ]),
    ]
    lines.append(
        "📁 <i>Biriktirilgan fayllar yo'q.</i>" if not resources
        else f"📎 <b>{len(resources)} ta fayl</b> — yuklab olish uchun bosing 👇"
    )

    await query.edit_message_text(
        "\n".join(lines),
        parse_mode="HTML",
        reply_markup=resources_keyboard(resources, course_id, position),
    )


@admin_only
async def resource_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    chat_id = query.message.chat.id
    _, course_id, position_text, resource_text = query.data.split(":", 3)
    position = int(position_text)
    resource_index = int(resource_text)

    topic = await db.run(db.get_topic, chat_id, course_id, position)
    if topic is None:
        await query.answer("Mavzu topilmadi.", show_alert=True)
        return
    resources = json.loads(topic["resources_json"] or "[]")
    if resource_index >= len(resources):
        await query.answer("Fayl topilmadi.", show_alert=True)
        return
    resource = resources[resource_index]
    url = resource.get("url")
    if not url:
        await query.answer("Fayl havolasi yo'q.", show_alert=True)
        return

    await query.answer("⏳ Fayl yuklanmoqda…")
    context.application.create_task(ui.action(context.bot, chat_id, ChatAction.UPLOAD_DOCUMENT))

    user = await db.run(db.get_user, chat_id)
    storage_state = (
        crypto.decrypt_json_for(chat_id, user["session_enc"]) if user and user["session_enc"] else None
    )
    if storage_state is None:
        await context.bot.send_message(
            chat_id, "Sessiya topilmadi, qaytadan login qiling:", reply_markup=login_prompt_keyboard()
        )
        return

    try:
        content, content_type = await tuit_lms.download_resource(storage_state, url)
    except Exception as exc:
        await context.bot.send_message(chat_id, f"❌ Faylni yuklab bo'lmadi: {exc}")
        return

    filename = tuit_lms.guess_filename(resource.get("name") or "fayl", content_type)
    await context.bot.send_document(chat_id, document=BytesIO(content), filename=filename)


subjects_menu_handler = MessageHandler(exact_filter(BTN_SUBJECTS), open_subjects)
subject_callback_handler = CallbackQueryHandler(subject_callback, pattern=r"^subj:")
topic_callback_handler = CallbackQueryHandler(topic_callback, pattern=r"^topic:")
resource_callback_handler = CallbackQueryHandler(resource_callback, pattern=r"^file:")
