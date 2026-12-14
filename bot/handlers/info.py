"""ℹ️ Ma'lumotlarim — talabaning shaxsiy ma'lumotlari (rasm, F.I.O, guruh,
o'qish yili/kurs, kontrakt to'langan/to'lanmaganligi, qarzdorlik va boshqalar).
"""

from __future__ import annotations

import base64
import html
import json
import re
from io import BytesIO

from telegram import Update
from telegram.ext import ContextTypes, MessageHandler

from .. import crypto, db, stickers, tuit_lms, ui
from ..access import admin_only
from ..keyboards import BTN_INFO, exact_filter


def _esc(text) -> str:
    return html.escape(str(text or ""), quote=False)


@admin_only
async def open_info(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat_id = update.effective_chat.id

    info = await db.run(db.get_student_info, chat_id)
    user = await db.run(db.get_user, chat_id)

    # Agar ma'lumot hali yo'q bo'lsa yoki bo'sh bo'lsa, LMS'dan olishga urinish
    if info is None or not info.get("name"):
        if user and user.get("session_valid") and user.get("session_enc"):
            storage_state = crypto.decrypt_json_for(chat_id, user["session_enc"])
            if storage_state:
                loader = await ui.Loader(
                    context.bot, chat_id, "Ma'lumotlaringiz yuklanmoqda",
                    hints=("LMS profilingiz ochilmoqda…", "Kontrakt ma'lumotlari olinmoqda…"),
                ).start()
                try:
                    profile = await tuit_lms.fetch_student_profile(storage_state)
                    if profile.get("ok"):
                        await db.run(
                            db.save_student_info, chat_id,
                            json.dumps(profile, ensure_ascii=False)
                        )
                        info = profile
                except Exception:
                    pass
                await loader.close()

    subjects = await db.run(db.get_subjects, chat_id)
    tg_name = user["full_name"] if user and user.get("full_name") else ""
    tg_username = f"@{user['username']}" if user and user.get("username") else ""

    # ---- Profil kartochkasi
    name = (info.get("name") if info else "") or tg_name
    group = info.get("group") if info else ""
    year = info.get("year") if info else ""
    if not group and subjects:
        for s in subjects:
            pairs = tuit_lms.split_stream_groups(s["streams"], s["teachers"])
            for p in pairs:
                if p.get("code"):
                    base = re.sub(r"-\d+$", "", p["code"]).strip()
                    if base:
                        group = base
                        break

    profile: list[str] = []
    if name:
        profile.append(f"👤 <b>{_esc(name)}</b>")
    if info and info.get("studentId"):
        profile.append(f"🆔 Talaba raqami: <code>{_esc(info['studentId'])}</code>")
    group_year = []
    if group:
        group_year.append(f"👥 Guruh: <code>{_esc(group)}</code>")
    if year:
        group_year.append(f"🎓 {_esc(year)}-kurs")
    if group_year:
        profile.append("  ·  ".join(group_year))
    if info:
        if info.get("direction"):
            details = _esc(info["direction"])
            if info.get("degree"):
                details += f" ({_esc(info['degree'])})"
            profile.append(f"🏛 Yo'nalish: {details}")
        if info.get("education_type"):
            profile.append(f"📖 Ta'lim shakli: {_esc(info['education_type'])}")
        if info.get("supervisor"):
            profile.append(f"👨‍🏫 Murabbiy: {_esc(info['supervisor'])}")
        if info.get("birth_date"):
            profile.append(f"📅 Tug'ilgan sana: {_esc(info['birth_date'])}")

    lines = ["🎓 <b>Talaba kartasi</b>", ""]
    if profile:
        lines += [ui.quote(profile), ""]

    # ---- Kontrakt
    contract = info.get("contract") if info else None
    if contract and isinstance(contract, dict):
        c_year = contract.get("year") or "Joriy yil"
        total = contract.get("total") or "—"
        paid = contract.get("paid") or "—"
        debt = contract.get("debt") or "0"
        pct = contract.get("pct") or ""

        status_icon = "✅" if (debt == "0" or debt == "0 söm" or "100" in pct) else "⚠️"
        card = [
            f"💰 Miqdori: <b>{_esc(total)}</b>",
            f"{status_icon} To'langan: <b>{_esc(paid)}</b>" + (f" ({_esc(pct)})" if pct else ""),
        ]
        m = re.search(r"\d+(?:[.,]\d+)?", pct)
        if m:
            card.append(f"<code>{ui.bar(float(m.group().replace(',', '.')), 100)}</code>")
        card.append(f"📊 Qarzdorlik: <b>{_esc(debt)}</b>")
        prev = contract.get("prev_years", [])
        if prev:
            card.append(f"📜 Oldingi yillar: <i>{_esc(', '.join(prev))}</i>")
        lines += [f"💳 <b>Kontrakt · {_esc(c_year)}</b>", ui.quote(card)]
    elif contract and isinstance(contract, str):
        lines += ["💳 <b>Kontrakt</b>", ui.quote(_esc(contract))]
    else:
        lines += ["💳 <b>Kontrakt</b>", ui.quote("<i>Ma'lumot topilmadi</i>")]

    # ---- Holat
    state: list[str] = []
    if subjects:
        total_att = sum(int(s.get("attendance_summary") or 0) for s in subjects)
        state.append(f"📚 Fanlar: <b>{len(subjects)} ta</b>  ·  ⚠️ NB: <b>{total_att} ta</b>")
    state.append("🔐 LMS sessiyasi: 🟢 faol" if user and user.get("session_valid") else "🔐 LMS sessiyasi: 🔴 tugagan")
    if tg_username:
        state.append(f"💬 Telegram: {_esc(tg_username)}")
    lines += ["", "📊 <b>Holat</b>", ui.quote(state)]

    text = "\n".join(lines)

    # Rasm yuborish (data:image/...;base64,... yoki URL)
    photo_raw = info.get("photo") if info else None
    if photo_raw:
        photo_bytes = None
        if photo_raw.startswith("data:"):
            try:
                b64_part = photo_raw.split(",", 1)[1]
                photo_bytes = base64.b64decode(b64_part)
            except Exception:
                photo_bytes = None
        if photo_bytes:
            try:
                if ui.visible_len(text) <= 1024:
                    await update.effective_message.reply_photo(
                        photo=BytesIO(photo_bytes),
                        caption=text,
                        parse_mode="HTML",
                    )
                    return
                else:
                    await update.effective_message.reply_photo(
                        photo=BytesIO(photo_bytes),
                        caption=f"👤 <b>{_esc(name)}</b>\n👥 Guruh: <code>{_esc(group)}</code>",
                        parse_mode="HTML",
                    )
            except Exception:
                pass
        elif photo_raw.startswith("http"):
            try:
                if ui.visible_len(text) <= 1024:
                    await update.effective_message.reply_photo(
                        photo=photo_raw,
                        caption=text,
                        parse_mode="HTML",
                    )
                    return
            except Exception:
                pass

    # Agar rasm bo'lmasa o'rdak stiker yuboriladi
    await stickers.send(context.bot, chat_id, "info")
    await update.effective_message.reply_text(text, parse_mode="HTML")


info_menu_handler = MessageHandler(exact_filter(BTN_INFO), open_info)
