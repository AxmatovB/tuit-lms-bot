"""Dars jadvali mantiqi va chiroyli ko'rinishi.

TUIT ``initCalendar([...])`` ikki xil ko'rinishda kelishi mumkin:

1. **Shablon** — har dars bir marta (bitta "namuna" haftada) ``type`` bilan:
   1 = har hafta, 2 = toq hafta, 3 = juft hafta. Belgisi: bitta hafta ichida
   ham toq, ham juft darslar bor (yoki faqat bitta hafta berilgan).
2. **Sanali** — har bir dars har hafta uchun alohida sana bilan.

``events_for_date`` ikkalasini ham to'g'ri ishlaydi: shablonda kun nomi +
toq/juft paritet bo'yicha, sanalida esa aniq sana bo'yicha (oraliqdan
tashqaridagi kunlar uchun — eng yaqin haftadan proyeksiya).

Toq/juft paritet shablon rejimida hafta raqamidan hisoblanadi; agar teskari
chiqsa, admin 📅 Dars jadvali → 🔁 tugmasi bilan almashtiradi
(``bot_settings.week_parity_flip``).
"""

from __future__ import annotations

import hashlib
import html
import re
from datetime import date, timedelta

from .tuit_schedule import WEEKDAYS_UZ

MONTHS_UZ = [
    "yanvar", "fevral", "mart", "aprel", "may", "iyun",
    "iyul", "avgust", "sentabr", "oktabr", "noyabr", "dekabr",
]
_CLOCKS = "🕛🕐🕑🕒🕓🕔🕕🕖🕗🕘🕙🕚"
_CLOCKS_HALF = "🕧🕜🕝🕞🕟🕠🕡🕢🕣🕤🕥🕦"
TOQ, JUFT = "Toq hafta", "Juft hafta"
_DIVIDER = "┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈"


# ------------------------------------------------------------------ yordamchi

def _monday(d: date) -> date:
    return d - timedelta(days=d.weekday())


def _date(e: dict) -> date | None:
    try:
        return date.fromisoformat(e.get("date") or "")
    except ValueError:
        return None


def human_date(d: date) -> str:
    return f"{d.day}-{MONTHS_UZ[d.month - 1]}"


def clock_emoji(time_text: str) -> str:
    try:
        hour, minute = (int(x) for x in time_text.split(":")[:2])
    except ValueError:
        return "🕘"
    return (_CLOCKS_HALF if minute >= 30 else _CLOCKS)[hour % 12]


def _kind_icon(kind: str) -> str:
    if kind == "Ma'ruza":
        return "📖 Ma'ruza"
    if kind == "Amaliyot":
        return "🛠 Amaliyot"
    return ""


def _esc(text: str) -> str:
    return html.escape(text or "", quote=False)


def time_range(e: dict) -> str:
    start = e.get("time") or ""
    end = e.get("end_time") or ""
    return f"{start}–{end}" if start and end and end != start else start


# ------------------------------------------------------------------ o'qituvchi

# Jadvaldagi fan nomi oxirida guruh kodi bo'ladi: "Fan nomi-RST002" yoki
# "Fan nomi-RST002-1" (ba'zan "/" qoldiqlari bilan: "Fan (B)/-BIO002/").
_STREAM_CODE_RE = re.compile(r"-\s*([A-Za-z]{2,}\d+(?:-\d+)?)\W*$")
_CODE_ONLY_RE = re.compile(r"[A-Za-z]{2,}\d+(?:-\d+)?")


def stream_code(subject: str) -> str:
    m = _STREAM_CODE_RE.search((subject or "").replace("/", ""))
    return m.group(1).upper() if m else ""


def teacher_map(subject_rows) -> dict[str, str]:
    """LMS fanlaridan (streams/teachers "###" bilan) guruh kodi -> o'qituvchi FIO."""
    from .tuit_lms import split_stream_groups

    out: dict[str, str] = {}
    for row in subject_rows or []:
        for pair in split_stream_groups(row["streams"] or "", row["teachers"] or ""):
            teacher = html.unescape(pair["teacher"] or "").strip()
            if teacher and _CODE_ONLY_RE.fullmatch(pair["code"] or ""):
                out.setdefault(pair["code"].upper(), teacher)
    return out


def with_teachers(events: list[dict], tmap: dict[str, str]) -> list[dict]:
    """Har bir darsga ``teacher`` (va aniqlanmagan bo'lsa ``lesson_kind``) qo'shadi."""
    if not tmap:
        return events
    from .tuit_lms import stream_kind

    out = []
    for e in events:
        code = stream_code(e.get("subject", ""))
        teacher = tmap.get(code) if code else None
        if teacher or (code and not e.get("lesson_kind")):
            e = dict(e)
            if teacher:
                e["teacher"] = teacher
            if code and not e.get("lesson_kind"):
                e["lesson_kind"] = "Amaliyot" if stream_kind(code) == "amaliyot" else "Ma'ruza"
        out.append(e)
    return out


# ------------------------------------------------------------------ mantiq

def is_template_style(events: list[dict]) -> bool:
    dated = [(d, e) for e in events if (d := _date(e))]
    if not dated:
        return False
    weeks: dict[date, set[str]] = {}
    for d, e in dated:
        weeks.setdefault(_monday(d), set()).add(e.get("week_type") or "")
    if len(weeks) <= 1:
        return True
    return any({TOQ, JUFT} <= types for types in weeks.values())


def has_parity(events: list[dict]) -> bool:
    return any((e.get("week_type") or "") in (TOQ, JUFT) for e in events)


def week_parity(d: date, flip: bool = False) -> str:
    """Shablon rejimida berilgan kun qaysi haftaga (toq/juft) tushishi."""
    odd = d.isocalendar().week % 2 == 1
    if flip:
        odd = not odd
    return TOQ if odd else JUFT


def events_for_date(events: list[dict], d: date, flip: bool = False) -> list[dict]:
    iso = d.isoformat()
    day_name = WEEKDAYS_UZ[d.weekday()]
    dated = [e for e in events if _date(e)]

    if not dated:
        # Sanasiz (matn bloklari) rejim — faqat kun nomi bo'yicha.
        return [e for e in events if e.get("day_name") == day_name]

    def place(e: dict) -> dict:
        return {**e, "date": iso, "day_name": day_name}

    if is_template_style(events):
        parity = week_parity(d, flip)
        out = {}
        for e in dated:
            if _date(e).weekday() != d.weekday():
                continue
            wt = e.get("week_type") or ""
            if wt in (TOQ, JUFT) and wt != parity:
                continue
            out.setdefault((e.get("time"), e.get("subject"), e.get("room")), place(e))
        return sorted(out.values(), key=lambda e: e.get("time") or "")

    dates = sorted(e["date"] for e in dated)
    if dates[0] <= iso <= dates[-1]:
        return sorted((e for e in dated if e["date"] == iso), key=lambda e: e.get("time") or "")

    # Oraliqdan tashqarida — har bir darsni o'z sanasidan 2 haftalik qadam
    # bilan (toq/juft) yoki har hafta proyeksiya qilamiz.
    out = {}
    for e in dated:
        ed = _date(e)
        if ed.weekday() != d.weekday():
            continue
        wt = e.get("week_type") or ""
        if wt in (TOQ, JUFT) and ((_monday(d) - _monday(ed)).days // 7) % 2:
            continue
        out.setdefault((e.get("time"), e.get("subject"), e.get("room")), place(e))
    return sorted(out.values(), key=lambda e: e.get("time") or "")


def week_label(events: list[dict], d: date, flip: bool = False) -> str:
    if not has_parity(events):
        return ""
    if is_template_style(events):
        return week_parity(d, flip)
    return ""


def _template_key(e: dict) -> tuple:
    d = _date(e)
    weekday = d.weekday() if d else e.get("day_name", "")
    return (str(weekday), e.get("time") or "", e.get("subject") or "", e.get("room") or "",
            e.get("week_type") or "")


def fingerprint(events: list[dict]) -> str:
    keys = sorted({_template_key(e) for e in events})
    return hashlib.sha1(repr(keys).encode("utf-8")).hexdigest()


def diff(old: list[dict], new: list[dict]) -> tuple[list[tuple], list[tuple]]:
    old_k = {_template_key(e) for e in old}
    new_k = {_template_key(e) for e in new}
    return sorted(new_k - old_k), sorted(old_k - new_k)


# ------------------------------------------------------------------ ko'rinish

def _lesson_lines(idx: int | None, e: dict) -> list[str]:
    """Bitta dars — kartochka ichidagi 2-4 qator."""
    extra = []
    kind = _kind_icon(e.get("lesson_kind", ""))
    if kind:
        extra.append(kind)
    wt = e.get("week_type") or ""
    if wt in (TOQ, JUFT):
        extra.append(f"🔁 {wt}")
    room = f"  📍 <code>{_esc(e['room'])}</code>" if e.get("room") else ""
    num = f"<b>{idx}.</b> " if idx is not None else ""
    lines = [
        f"{num}{clock_emoji(e.get('time', ''))} <code>{time_range(e) or '—'}</code>{room}",
        f"<b>{_esc(e.get('subject', ''))}</b>",
    ]
    if extra:
        lines.append(" · ".join(extra))
    if e.get("teacher"):
        lines.append(f"👨‍🏫 {_esc(e['teacher'])}")
    return lines


def _quote(lines: list[str]) -> str:
    return "<blockquote>" + "\n".join(lines) + "</blockquote>"


def format_day(d: date, events: list[dict], today: date | None = None, show_empty: bool = True,
               spacious: bool = False) -> str:
    """Bir kun: sarlavha + darslar kartochkasi. ``spacious`` — darslar orasida bo'sh qator."""
    if today and d == today:
        title = f"📍 <b>{WEEKDAYS_UZ[d.weekday()]}</b> · {human_date(d)}  <i>— bugun</i>"
    elif today and d == today + timedelta(days=1):
        title = f"📌 <b>{WEEKDAYS_UZ[d.weekday()]}</b> · {human_date(d)}  <i>— ertaga</i>"
    else:
        title = f"📌 <b>{WEEKDAYS_UZ[d.weekday()]}</b> · {human_date(d)}"
    if not events:
        return title + ("\n" + _quote(["🌿 <i>Dars yo'q — dam olish kuni</i>"]) if show_empty else "")
    body: list[str] = []
    for i, e in enumerate(events, 1):
        if spacious and body:
            body.append("")
        body.extend(_lesson_lines(i, e))
    return title + "\n" + _quote(body)


def format_week(events: list[dict], week_start: date, today: date, flip: bool = False) -> str:
    week_end = week_start + timedelta(days=5)
    if week_start.month == week_end.month:
        span = f"{week_start.day}–{week_end.day} {MONTHS_UZ[week_end.month - 1]}"
    else:
        span = f"{human_date(week_start)} – {human_date(week_end)}"
    label = week_label(events, week_start, flip)
    header = ["🗓 <b>Haftalik dars jadvali</b>", f"<i>{span}{' · ' + label if label else ''}</i>", ""]

    blocks, total, busy_days = [], 0, 0
    for offset in range(7):
        d = week_start + timedelta(days=offset)
        day_events = events_for_date(events, d, flip)
        if offset == 6 and not day_events:
            continue  # yakshanba bo'sh bo'lsa ko'rsatmaymiz
        total += len(day_events)
        busy_days += bool(day_events)
        blocks.append(format_day(d, day_events, today))

    if not total:
        return "\n".join(header + [_quote(["🌴 <i>Bu hafta uchun darslar topilmadi.</i>"])])
    footer = ["", f"📊 Jami: <b>{total}</b> ta dars · <b>{busy_days}</b> kun"]
    return "\n".join(header + ["\n".join(blocks)] + footer)


def format_morning(events: list[dict], d: date) -> str:
    return (
        "☀️ <b>Xayrli tong!</b>\n"
        f"Bugun sizda <b>{len(events)} ta</b> dars bor:\n\n"
        + format_day(d, events, spacious=True)
        + "\n\n💪 Kuningiz barakali o'tsin!"
    )


def format_evening(events: list[dict], d: date) -> str:
    return (
        "🌙 <b>Ertangi darslaringiz</b>\n"
        f"Ertaga <b>{len(events)} ta</b> dars:\n\n"
        + format_day(d, events, spacious=True)
        + "\n\n🎒 Kerakli narsalarni tayyorlab qo'ying va vaqtliroq dam oling.\n✨ Xayrli tun!"
    )


def format_reminder(e: dict, minutes_left: int) -> str:
    when = "1 soatdan keyin" if minutes_left >= 55 else f"{max(minutes_left, 1)} daqiqadan keyin"
    return "\n".join([
        f"⏰ <b>{when} dars boshlanadi!</b>",
        "",
        _quote(_lesson_lines(None, e)),
        "",
        "🏃 Kechikmang 😉",
    ])


def format_change(added: list[tuple], removed: list[tuple]) -> str:
    def row(k: tuple) -> str:
        weekday, time_text, subject, room, wt = k
        day = WEEKDAYS_UZ[int(weekday)] if str(weekday).isdigit() else weekday
        tail = f" · 📍 <code>{_esc(room)}</code>" if room else ""
        tag = f" · 🔁 {wt}" if wt in (TOQ, JUFT) else ""
        return f"<b>{day}</b> <code>{time_text}</code>{tail}{tag}\n{_esc(subject)}"

    lines = ["🔄 <b>Dars jadvali yangilandi!</b>"]
    if added:
        lines += ["", "➕ <b>Qo'shildi:</b>", _quote([row(k) for k in added[:10]])]
    if removed:
        lines += ["", "➖ <b>Olib tashlandi:</b>", _quote([row(k) for k in removed[:10]])]
    lines += ["", "To'liq ko'rish uchun 🗓 <b>To'liq grafik</b> tugmasini bosing."]
    return "\n".join(lines)
