from __future__ import annotations

import html
import json
from datetime import datetime

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, LinkPreviewOptions, Update
from telegram.constants import ChatAction
from telegram.error import BadRequest
from telegram.ext import CallbackQueryHandler, CommandHandler, ContextTypes, MessageHandler, filters

from .. import crypto, db, stickers, sync, tuit_lms, ui
from ..access import admin_only
from ..config import TIMEZONE
from ..keyboards import (
    BTN_TASKS,
    exact_filter,
    login_prompt_keyboard,
    subjects_keyboard,
)
from .common import fresh_sync

# chat_id -> (course_id, task_id, task_title) — fayl yuklash holati
_pending_upload: dict[int, tuple[str, str, str]] = {}

_KIND_TITLES = {"amaliy": "🛠 <b>Amaliy mashg'ulotlar</b>", "maruza": "📖 <b>Ma'ruza topshiriqlari</b>", "boshqa": "📄 <b>Mustaqil ishlar</b>"}
_NO_PREVIEW = LinkPreviewOptions(is_disabled=True)
_MAX_LEN = 3900
_ALLOWED_EXT = {"zip", "rar", "doc", "docx", "pdf", "ppt", "pptx", "jpg", "png"}


def _esc(text: str) -> str:
    return html.escape(text or "", quote=False)


def _now() -> datetime:
    return datetime.now(TIMEZONE).replace(tzinfo=None)


def _status(row, payload: dict) -> tuple[str, str, int]:
    """(belgi, izoh, tartib)."""
    if row["grade"]:
        mx = payload.get("max_grade")
        return "✅", f"⭐ <b>{_esc(row['grade'])}{' / ' + _esc(mx) if mx else ''} ball</b>", 4
    if row["submitted"]:
        return "📤", "<i>yuborilgan (baho kutilmoqda)</i>", 3
    iso = payload.get("deadline_iso")
    if iso:
        try:
            left = datetime.fromisoformat(iso) - _now()
        except ValueError:
            left = None
        if left is not None:
            short = datetime.fromisoformat(iso).strftime("%d.%m %H:%M")
            if left.total_seconds() < 0:
                return "❌", f"⏰ {short} · <i>muddat o'tgan</i>", 2
            hours = int(left.total_seconds() // 3600)
            if hours < 24:
                return "🔥", f"⏰ {short} · <b>{max(hours, 0)} soat qoldi!</b>", 0
            return "⏳", f"⏰ {short} · {hours // 24} kun qoldi", 1
    if payload.get("deadline"):
        return "⏳", f"⏰ {_esc(payload['deadline'])}", 1
    return "▫️", "<i>muddat ko'rsatilmagan</i>", 1


def _links(payload: dict) -> str:
    parts = []
    for f in payload.get("sample_files", [])[:2]:
        parts.append(f"📎 <a href=\"{html.escape(f['url'])}\">Topshiriq fayli</a>")
    for f in payload.get("my_files", [])[:2]:
        parts.append(f"📤 <a href=\"{html.escape(f['url'])}\">Yuklangan faylim</a>")
    return " · ".join(parts)


def _summary(rows) -> dict:
    s = {"total": len(rows), "graded": 0, "sent": 0, "pending": 0, "late": 0}
    for r in rows:
        payload = json.loads(r["payload_json"] or "{}")
        icon, _, _ = _status(r, payload)
        if icon == "✅":
            s["graded"] += 1
        elif icon == "📤":
            s["sent"] += 1
        elif icon == "❌":
            s["late"] += 1
        else:
            s["pending"] += 1
    return s


async def _subjects_view(chat_id: int) -> tuple[str, object] | None:
    subjects = await db.get_subjects(chat_id)
    if not subjects:
        return None
    all_rows = await db.get_tasks(chat_id)
    counts: dict[str, str] = {}
    for s in subjects:
        rows = [r for r in all_rows if r["course_id"] == s["course_id"]]
        if not rows:
            counts[s["course_id"]] = "· —"
            continue
        sm = _summary(rows)
        badge = f"· {sm['total']}📄"
        if sm["pending"]:
            badge += f" {sm['pending']}⏳"
        if sm["graded"]:
            badge += f" {sm['graded']}✅"
        counts[s["course_id"]] = badge

    total = _summary(all_rows)
    done = total["graded"] + total["sent"]
    pct = round(done * 100 / total["total"]) if total["total"] else 0
    text = (
        "📄 <b>Mustaqil ishlar va topshiriqlar</b>\n\n"
        + ui.quote([
            f"📊 Jami: <b>{total['total']} ta</b> vazifa",
            f"✅ {total['graded']} baholangan  ·  📤 {total['sent']} yuborilgan",
            f"⏳ {total['pending']} kutilmoqda  ·  ❌ {total['late']} muddati o'tgan",
            f"<code>{ui.bar(done, total['total'])}</code>  <b>{pct}%</b> topshirilgan",
        ])
        + "\n\n<i>Tugmada: 📄 jami · ⏳ kutilmoqda · ✅ baholangan</i>\n"
        "👇 <i>Kerakli fanni tanlang:</i>"
    )
    return text, subjects_keyboard(subjects, "task", counts)


async def _detail_text_and_rows(chat_id: int, course_id: str) -> tuple[str, list]:
    subjects = await db.get_subjects(chat_id)
    subject = next((s["subject"] for s in subjects if s["course_id"] == course_id), "Fan")
    rows = await db.get_tasks_by_course(chat_id, course_id)
    if not rows:
        return (
            f"📄 <b>{_esc(subject)}</b>\n\n"
            + ui.quote("🌿 <i>Bu fan bo'yicha hozircha vazifa joylanmagan.</i>")
        ), []

    sm = _summary(rows)
    lines = [
        f"📄 <b>{_esc(subject)}</b>",
        f"<i>{sm['total']} ta vazifa · ✅ {sm['graded']} · 📤 {sm['sent']} · ⏳ {sm['pending']} · ❌ {sm['late']}</i>",
        f"<code>{ui.bar(sm['graded'] + sm['sent'], sm['total'])}</code>",
    ]
    by_kind: dict[str, list] = {}
    for r in rows:
        by_kind.setdefault(r["kind"] or "boshqa", []).append(r)

    # O'qituvchi joylagan tartibda (eng birinchi yuklangan vazifa birinchi turadi)
    for kind in ("amaliy", "maruza", "boshqa"):
        items = by_kind.get(kind)
        if not items:
            continue
        lines += ["", _KIND_TITLES[kind]]
        decorated = []
        for r in items:
            payload = json.loads(r["payload_json"] or "{}")
            decorated.append((_status(r, payload), r, payload))

        # Tartib: LMS jadvalidagi tartib (order_index) va deadline bo'yicha
        decorated.sort(key=lambda x: (x[2].get("order_index", 0), x[2].get("deadline_iso") or ""))

        for i, ((icon, note, _), r, payload) in enumerate(decorated, 1):
            lines.append(f"{icon} <b>{i}. {_esc(r['title'])}</b>")
            lines.append(f"      {note}")
            teacher = payload.get("teacher")
            if teacher:
                lines.append(f"      👨‍🏫 {_esc(teacher)}")
            links = _links(payload)
            if links:
                lines.append(f"      {links}")

    text = "\n".join(lines)
    if len(text) > _MAX_LEN:
        text = text[:_MAX_LEN].rsplit("\n", 1)[0] + "\n…"
    return text, rows


def _detail_keyboard(course_id: str, rows: list) -> InlineKeyboardMarkup:
    """Tugmalar: agar topshiriladigan vazifalar bo'lsa, '📤 Vazifa topshirish' tugmasi qo'shiladi."""
    uploadable = []
    for r in rows:
        payload = json.loads(r["payload_json"] or "{}")
        if payload.get("task_id"):
            uploadable.append(r)

    keyboard_rows = []
    if uploadable:
        keyboard_rows.append([InlineKeyboardButton("📤 Vazifa topshirish (fayl yuklash)", callback_data=f"taskup:{course_id}")])

    keyboard_rows.append([
        InlineKeyboardButton("🔄 Yangilash", callback_data=f"task:r:{course_id}"),
        InlineKeyboardButton("⬅️ Fanlar", callback_data="task:back"),
    ])
    return InlineKeyboardMarkup(keyboard_rows)


@admin_only
async def open_tasks(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat_id = update.effective_chat.id
    if not await fresh_sync(update, context, chat_id):
        return
    view = await _subjects_view(chat_id)
    if view is None:
        await update.effective_message.reply_text("📭 Fanlar topilmadi.")
        return
    await db.log_activity(chat_id, "tasks_view")
    await stickers.send(context.bot, chat_id, "tasks")
    text, markup = view
    await update.effective_message.reply_text(text, parse_mode="HTML", reply_markup=markup)


@admin_only
async def task_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    chat_id = query.message.chat.id
    parts = query.data.split(":")

    if parts[1] == "back":
        await query.answer("⬅️ Fanlar ro'yxati")
        view = await _subjects_view(chat_id)
        if view:
            await query.edit_message_text(view[0], parse_mode="HTML", reply_markup=view[1])
        return

    if parts[1] == "r":
        course_id = parts[2]
        await query.answer("⏳ Yangilanmoqda...")
        status = await sync.sync_lms(context.bot, chat_id, notify=True)
        if status not in ("ok", "fresh"):
            await context.bot.send_message(
                chat_id, "📡 TUIT javob bermadi yoki sessiya tugagan — oxirgi ma'lumot ko'rsatilmoqda."
            )
    else:
        course_id = parts[1]
        await query.answer("📄 Vazifalar ochilmoqda…")

    text, rows = await _detail_text_and_rows(chat_id, course_id)
    try:
        await query.edit_message_text(
            text, parse_mode="HTML", reply_markup=_detail_keyboard(course_id, rows),
            link_preview_options=_NO_PREVIEW,
        )
    except BadRequest as exc:
        if "not modified" not in str(exc).lower():
            raise


@admin_only
async def task_upload_select_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Foydalanuvchi 'Vazifa topshirish' tugmasini bosdi — qaysi vazifaligini tanlatamiz."""
    query = update.callback_query
    await query.answer()
    chat_id = query.message.chat.id
    parts = query.data.split(":", 1)  # taskup:<course_id>
    course_id = parts[1]

    rows = await db.get_tasks_by_course(chat_id, course_id)
    uploadable = []
    for r in rows:
        payload = json.loads(r["payload_json"] or "{}")
        t_id = payload.get("task_id")
        if t_id:
            uploadable.append({
                "title": r["title"], "task_id": t_id, "submitted": r["submitted"], "grade": r["grade"],
                "order": payload.get("order_index", 0),
            })
    uploadable.sort(key=lambda u: u["order"])  # o'qituvchi joylagan tartibda

    if not uploadable:
        await query.answer("Bu fan bo'yicha tizimga yuklanadigan vazifa topilmadi.", show_alert=True)
        return

    btn_rows = []
    for u in uploadable:
        mark = "🔁" if u["submitted"] else "📤"
        status_suffix = " · qayta yuborish" if u["submitted"] else ""
        btn_rows.append([
            InlineKeyboardButton(
                f"{mark} {u['title'][:36]}{status_suffix}",
                callback_data=f"taskupdo:{course_id}:{u['task_id']}"
            )
        ])
    btn_rows.append([InlineKeyboardButton("⬅️ Orqaga", callback_data=f"task:{course_id}")])

    await query.edit_message_text(
        "📤 <b>Vazifa topshirish</b>\n\n"
        "<blockquote>Qaysi vazifa uchun fayl yuklamoqchisiz?\n"
        "<i>📤 birinchi marta · 🔁 qayta yuborish</i></blockquote>\n"
        "👇 <i>Vazifani tanlang:</i>",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(btn_rows),
    )


@admin_only
async def task_upload_do_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Vazifa tanlandi — faylni jo'natish so'raladi."""
    query = update.callback_query
    await query.answer()
    chat_id = query.message.chat.id
    parts = query.data.split(":", 2)  # taskupdo:<course_id>:<task_id>
    course_id = parts[1]
    task_id = parts[2]

    # Vazifa nomini topish
    rows = await db.get_tasks_by_course(chat_id, course_id)
    task_title = "Vazifa"
    for r in rows:
        payload = json.loads(r["payload_json"] or "{}")
        if payload.get("task_id") == task_id:
            task_title = r["title"]
            break

    _pending_upload[chat_id] = (course_id, task_id, task_title)

    await query.edit_message_text(
        f"📎 <b>{_esc(task_title)}</b>\n\n"
        "Topshirmoqchi bo'lgan faylingizni botga <b>hujjat (file / document)</b> sifatida yuboring 👇\n\n"
        "<blockquote>📦 Maksimal hajm: <b>20 MB</b> (Telegram cheklovi)\n"
        "🗂 Formatlar: zip, rar, doc, docx, pdf, ppt, pptx, jpg, png</blockquote>\n"
        "❌ Bekor qilish: /cancel",
        parse_mode="HTML",
    )


@admin_only
async def cancel_upload(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Fayl yuklashni bekor qilish."""
    chat_id = update.effective_chat.id
    if chat_id in _pending_upload:
        _pending_upload.pop(chat_id, None)
        await stickers.send(context.bot, chat_id, "cancel")
        await update.effective_message.reply_text("❌ Fayl yuklash bekor qilindi.")
    else:
        await update.effective_message.reply_text("Hech qanday faol amal yo'q.")


@admin_only
async def task_file_upload_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Foydalanuvchi yuborgan faylni qabul qilib, LMS'ga yuklaydi."""
    chat_id = update.effective_chat.id
    if chat_id not in _pending_upload:
        return

    course_id, task_id, task_title = _pending_upload[chat_id]
    doc = update.effective_message.document
    if doc is None:
        await update.effective_message.reply_text("❌ Iltimos, faylni 'hujjat' (document) ko'rinishida yuboring.")
        return

    # Telegram Bot API botga 20 MB dan katta faylni yuklab olishga ruxsat bermaydi
    if doc.file_size and doc.file_size > 20 * 1024 * 1024:
        await update.effective_message.reply_text(
            "❌ Bot orqali eng ko'pi <b>20 MB</b> fayl yuborish mumkin (Telegram cheklovi).\n"
            "Faylni siqib qayta yuboring yoki /cancel bosing.", parse_mode="HTML",
        )
        return
    ext = (doc.file_name or "").rsplit(".", 1)[-1].lower() if "." in (doc.file_name or "") else ""
    if ext not in _ALLOWED_EXT:
        await update.effective_message.reply_text(
            "❌ LMS faqat shu turdagi fayllarni qabul qiladi: "
            "<b>zip, rar, doc, docx, pdf, ppt, pptx, jpg, png</b>.\n"
            "Boshqa fayl yuboring yoki /cancel bosing.", parse_mode="HTML",
        )
        return
    _pending_upload.pop(chat_id, None)

    user = await db.get_user(chat_id)
    if not user or not user.get("session_valid") or not user.get("session_enc"):
        await update.effective_message.reply_text(
            "🔐 LMS sessiyasi topilmadi. Qayta kiring:", reply_markup=login_prompt_keyboard()
        )
        return

    storage_state = crypto.decrypt_json_for(chat_id, user["session_enc"])
    if storage_state is None:
        await update.effective_message.reply_text("Sessiya o'qilmadi.", reply_markup=login_prompt_keyboard())
        return

    loader = await ui.Loader(
        context.bot, chat_id, "Faylingiz LMS tizimiga yuklanmoqda",
        hints=("Fayl Telegram'dan olinmoqda…", "TUIT LMS'ga yuborilmoqda…", "Javob kutilmoqda…"),
        chat_action=ChatAction.UPLOAD_DOCUMENT,
    ).start()
    try:
        tg_file = await doc.get_file()
        file_bytes = await tg_file.download_as_bytearray()
        filename = doc.file_name or "vazifa.zip"
        result = await tuit_lms.upload_task_file(
            storage_state, task_id, bytes(file_bytes), filename, course_id
        )
    except Exception as exc:
        await loader.done(f"❌ <b>Xatolik yuz berdi:</b>\n<i>{_esc(str(exc)[:300])}</i>")
        return

    if result.get("ok"):
        await loader.close()
        await stickers.send(context.bot, chat_id, "success")
        await ui.send(
            context.bot, chat_id,
            "🎉 <b>Fayl muvaffaqiyatli qabul qilindi!</b>\n\n"
            + ui.quote([
                f"📁 Fayl: <b>{_esc(filename)}</b>",
                f"📝 Vazifa: <b>{_esc(task_title)}</b>",
            ])
            + "\n✅ Fayl TUIT LMS tizimiga yuklandi. O'qituvchi baholashini kuting.",
            effect="party",
        )
        await sync.sync_lms(context.bot, chat_id, notify=False)
    else:
        reason = str(result.get("reason", "Noma'lum xatolik"))
        await loader.done(
            "❌ <b>Faylni yuklab bo'lmadi</b>\n"
            + ui.quote(f"<i>{_esc(reason[:500])}</i>")
            + "\nQaytadan urinib ko'ring yoki fayl hajmi va formatini tekshiring."
        )


tasks_menu_handler = MessageHandler(exact_filter(BTN_TASKS), open_tasks)
task_callback_handler = CallbackQueryHandler(task_callback, pattern=r"^task:")
task_upload_select_handler = CallbackQueryHandler(task_upload_select_callback, pattern=r"^taskup:")
task_upload_do_handler = CallbackQueryHandler(task_upload_do_callback, pattern=r"^taskupdo:")
task_cancel_handler = CommandHandler("cancel", cancel_upload)
task_file_handler = MessageHandler(filters.Document.ALL & ~filters.COMMAND, task_file_upload_handler)
