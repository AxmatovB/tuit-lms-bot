"""TUIT dars jadvalini passport+PINFL orqali olish (Tkinter'siz, bot uchun).

Mantiq ``tuit_schedule_ui.py`` desktop dasturidan olingan va moslashtirilgan:
GET orqali CSRF token va sessiya cookie olinadi, so'ng passport/PIN bilan
POST yuboriladi. Natija HTML uch xil ko'rinishda bo'lishi mumkin:
1) "dars jadvali" JS kalendar (initCalendar([...])) — aniq sanali;
2) oddiy jadval (<table>);
3) div/card bloklari (hafta/kun matn ko'rinishida, sanasiz).
"""

from __future__ import annotations

import html
import json
import re
from datetime import date, timedelta
from html.parser import HTMLParser
from http.cookiejar import CookieJar
from urllib.parse import urlencode
from urllib.request import HTTPCookieProcessor, Request, build_opener

TUIT_URL = "https://lms.tuit.uz/schedule"
USER_AGENT = "TUIT-Schedule-Bot/1.0"

WEEKDAYS_UZ = ["Dushanba", "Seshanba", "Chorshanba", "Payshanba", "Juma", "Shanba", "Yakshanba"]
WEEK_TYPE_LABELS = {1: "Har hafta", 2: "Toq hafta", 3: "Juft hafta"}


def lesson_kind(color: str) -> str:
    """TUIT kalendar widjetining CSS class nomidan (yoki fan nomidagi so'zdan)
    ma'ruza/amaliyot turini taxmin qiladi. Aniqlab bo'lmasa bo'sh qatordir."""
    lower = (color or "").casefold()
    if any(k in lower for k in ("lecture", "lek", "maruza", "ma'ruza", "маъруза")):
        return "Ma'ruza"
    if any(k in lower for k in ("practice", "amaliy", "seminar", "lab")):
        return "Amaliyot"
    return ""


class PassportPinError(ValueError):
    pass


def validate_passport(passport: str) -> str:
    value = passport.strip().upper()
    if not re.fullmatch(r"[A-Z]{2}[0-9]{7}", value):
        raise PassportPinError("Passport 2 ta harf va 7 ta raqamdan iborat bo'lishi kerak: AA1234567")
    return value


def validate_pin(pin: str) -> str:
    value = pin.strip()
    if not re.fullmatch(r"[0-9]{14}", value):
        raise PassportPinError("PINFL aynan 14 ta raqamdan iborat bo'lishi kerak.")
    return value


class ScheduleHTMLParser(HTMLParser):
    """HTML ichidagi jadval(lar)ni umumiy ko'rinishda o'qiydi."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tables: list[list[dict]] = []
        self.table: list[dict] | None = None
        self.row: list[dict] | None = None
        self.cell: list[str] | None = None
        self.cell_tag: str | None = None

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        if tag == "table":
            if self.table is not None:
                self.tables.append(self.table)
            self.table = []
        elif tag == "tr" and self.table is not None:
            self.row = []
        elif tag in ("th", "td") and self.row is not None:
            self.cell = []
            self.cell_tag = tag

    def handle_endtag(self, tag):
        tag = tag.lower()
        if tag in ("th", "td") and self.cell is not None and self.row is not None:
            text = " ".join("".join(self.cell).split())
            self.row.append({"text": text, "header": self.cell_tag == "th"})
            self.cell = None
            self.cell_tag = None
        elif tag == "tr" and self.row is not None and self.table is not None:
            values = [x for x in self.row if x.get("text")]
            if values:
                self.table.append({"cells": values})
            self.row = None
        elif tag == "table" and self.table is not None:
            self.tables.append(self.table)
            self.table = None

    def handle_data(self, data):
        if self.cell is not None:
            self.cell.append(data)


class ScheduleBlockParser(HTMLParser):
    """Jadval table emas, div/card bloklari ko'rinishida kelganda matn bloklarini ajratadi."""

    BLOCK_TAGS = {"div", "p", "li", "section", "article", "h1", "h2", "h3", "h4", "h5", "h6", "td", "th"}
    SKIP_TAGS = {"script", "style", "noscript", "svg"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack: list[dict] = []
        self.blocks: list[str] = []
        self.skip_depth = 0

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        if tag in self.SKIP_TAGS:
            self.skip_depth += 1
            return
        if self.skip_depth:
            return
        if tag in self.BLOCK_TAGS:
            if self.stack:
                self.stack[-1]["has_child"] = True
            self.stack.append({"tag": tag, "parts": [], "has_child": False})
        elif tag == "br" and self.stack:
            self.stack[-1]["parts"].append("\\n")

    def handle_endtag(self, tag):
        tag = tag.lower()
        if tag in self.SKIP_TAGS:
            self.skip_depth = max(0, self.skip_depth - 1)
            return
        if self.skip_depth or tag not in self.BLOCK_TAGS:
            return
        for index in range(len(self.stack) - 1, -1, -1):
            if self.stack[index]["tag"] == tag:
                item = self.stack[index]
                self.stack = self.stack[:index]
                text = " ".join("".join(item["parts"]).split())
                if text and not item["has_child"]:
                    self.blocks.append(text)
                return

    def handle_data(self, data):
        if not self.skip_depth and self.stack:
            self.stack[-1]["parts"].append(data)


def parse_schedule_blocks(source: str) -> list[dict]:
    parser = ScheduleBlockParser()
    parser.feed(source)
    ignored = {
        "tuit lms — dars jadvali", "dars jadvali", "chiqish", "toq hafta", "juft hafta",
        "pasport seriya va raqami", "jshshir (pinfl)", "jadvalni ko'rish",
        "tizimga kirish", "copyright © 2021 of tashkent university of information technologies",
    }
    weekdays = {"dushanba", "seshanba", "chorshanba", "payshanba", "juma", "shanba", "yakshanba"}
    week = ""
    day = ""
    started = False
    rows: list[dict] = []
    seen = set()
    for raw in parser.blocks:
        text = " ".join(raw.split())
        lower = text.casefold()
        if not text:
            continue
        if "toq hafta" in lower:
            week = "Toq hafta"
            started = True
            continue
        if "juft hafta" in lower:
            week = "Juft hafta"
            started = True
            continue
        if not started:
            continue
        if lower in ignored:
            continue
        if lower in weekdays:
            day = text
            continue
        if any(x in lower for x in ["bunday maʼlumot", "recaptcha", "pasport seriya", "14 ta raqam"]):
            continue
        key = (week, day, text)
        if key not in seen:
            seen.add(key)
            rows.append({
                "date": "", "day_name": day, "time": "", "subject": text,
                "room": "", "color": "", "week_type": week, "raw_text": text,
                "lesson_kind": "",
            })
    return rows


def parse_calendar_json(source: str) -> list[dict]:
    """TUIT /schedule/view scriptidagi initCalendar([...]) eventlarini parse qiladi."""
    marker = "initCalendar("
    start = source.rfind(marker)
    if start < 0:
        return []
    start += len(marker)
    try:
        decoder = json.JSONDecoder()
        events, _ = decoder.raw_decode(source[start:].lstrip())
    except (json.JSONDecodeError, TypeError, ValueError):
        return []
    if not isinstance(events, list):
        return []

    rows: list[dict] = []
    for event in events:
        if not isinstance(event, dict):
            continue
        raw_start = str(event.get("start", ""))
        try:
            dt = _parse_iso(raw_start)
            event_date = dt.date().isoformat()
            day_name = WEEKDAYS_UZ[dt.weekday()] if 0 <= dt.weekday() < len(WEEKDAYS_UZ) else ""
            time_text = dt.strftime("%H:%M")
        except ValueError:
            event_date = raw_start[:10]
            day_name = ""
            time_text = raw_start[11:16]
        title = str(event.get("title", "")).replace(chr(92) + "n", "\n")
        parts = [p.strip() for p in title.splitlines() if p.strip()]
        room = parts[0] if parts else ""
        subject = parts[1] if len(parts) > 1 else (parts[0] if parts else title.strip())
        event_type = event.get("type")
        if isinstance(event_type, str) and event_type.strip().isdigit():
            event_type = int(event_type.strip())
        week_type = WEEK_TYPE_LABELS.get(event_type, "")
        kind = lesson_kind(str(event.get("className", "")))
        if kind == "":
            kind = lesson_kind(subject)
        rows.append({
            "date": event_date,
            "day_name": day_name,
            "time": time_text,
            "subject": subject,
            "room": room,
            "color": str(event.get("className", "")),
            "week_type": week_type,
            "raw_text": "",
            "lesson_kind": kind,
            "end_time": _end_time(event.get("end")),
            "type": event_type if isinstance(event_type, int) else None,
        })
    rows.sort(key=lambda r: (r["date"], r["time"]))
    return rows


def _end_time(raw) -> str:
    if not raw:
        return ""
    try:
        return _parse_iso(str(raw)).strftime("%H:%M")
    except ValueError:
        text = str(raw)
        return text[11:16] if len(text) >= 16 else ""


def _parse_iso(raw: str):
    from datetime import datetime
    return datetime.fromisoformat(raw.replace("Z", "+00:00"))


def extract_response_messages(source: str) -> list[str]:
    """Server qaytargan alert/error matnlarini PII'siz ajratadi."""
    messages = []
    for match in re.finditer(r'<(?:div|p|span)[^>]*(?:alert|error|danger|warning)[^>]*>(.*?)</(?:div|p|span)>', source, re.I | re.S):
        text = re.sub(r"(?is)<[^>]+>", " ", match.group(1))
        text = " ".join(html.unescape(text).split())
        if text and text not in messages:
            messages.append(text[:300])
    plain = " ".join(re.sub(r"(?is)<[^>]+>", " ", source).split())
    for phrase in ["Для этого сайта превышена", "reCAPTCHA Enterprise", "CAPTCHA", "Bunday maʼlumotlarga ega foydalanuvchi mavjud emas"]:
        if phrase.casefold() in plain.casefold() and phrase not in messages:
            messages.append(phrase)
    return messages


def parse_schedule_structured(source: str) -> dict:
    events = parse_calendar_json(source)
    if events:
        return {"mode": "dated", "events": events}

    parser = ScheduleHTMLParser()
    parser.feed(source)
    usable = [table for table in parser.tables if table]
    if usable:
        table = max(usable, key=lambda rows: (len(rows), max(len(r["cells"]) for r in rows)))
        header_index = next((i for i, row in enumerate(table) if any(c["header"] for c in row["cells"])), None)
        if header_index is not None:
            headers = [c["text"] or f"Ustun {i + 1}" for i, c in enumerate(table[header_index]["cells"])]
            data_rows = table[header_index + 1:]
        else:
            width = max(len(row["cells"]) for row in table)
            headers = [f"Ustun {i + 1}" for i in range(width)]
            data_rows = table
        width = max(len(row["cells"]) for row in data_rows) if data_rows else len(headers)
        if len(headers) < width:
            headers += [f"Ustun {i + 1}" for i in range(len(headers), width)]
        rows = []
        for row in data_rows:
            values = [c["text"] for c in row["cells"]]
            rows.append(values + [""] * (len(headers) - len(values)))
        return {"mode": "table", "headers": headers, "rows": rows}

    block_rows = parse_schedule_blocks(source)
    if block_rows:
        return {"mode": "weekly", "events": block_rows}

    messages = extract_response_messages(source)
    if messages:
        return {"mode": "message", "messages": messages}
    return {"mode": "empty"}


def fetch_schedule_structured(passport: str, pin: str) -> dict:
    """TUIT GET + CSRF/session + POST form workflow."""
    jar = CookieJar()
    opener = build_opener(HTTPCookieProcessor(jar))

    get_request = Request(TUIT_URL, headers={"User-Agent": USER_AGENT})
    with opener.open(get_request, timeout=25) as response:
        page = response.read().decode("utf-8", errors="replace")

    token_match = re.search(r'name=["\']_token["\'][^>]*value=["\']([^"\']+)', page, re.I)
    if not token_match:
        raise RuntimeError("TUIT sahifasidan CSRF token topilmadi.")
    token = html.unescape(token_match.group(1))

    body = urlencode({
        "_token": token,
        "passport": passport,
        "pin": pin,
        "g-recaptcha-response": "",
    }).encode("utf-8")
    post_request = Request(
        TUIT_URL,
        data=body,
        method="POST",
        headers={
            "User-Agent": USER_AGENT,
            "Content-Type": "application/x-www-form-urlencoded",
            "Accept": "text/html",
            "Referer": TUIT_URL,
        },
    )
    with opener.open(post_request, timeout=30) as response:
        result = response.read().decode("utf-8", errors="replace")

    return parse_schedule_structured(result)


def week_bounds(today: date) -> tuple[date, date]:
    start = today - timedelta(days=today.weekday())
    end = start + timedelta(days=6)
    return start, end


def select_today(result: dict, today: date) -> dict:
    mode = result.get("mode")
    if mode == "dated":
        today_iso = today.isoformat()
        items = [e for e in result["events"] if e["date"] == today_iso]
        return {"mode": "dated", "exact": True, "events": items}
    if mode == "weekly":
        day_name = WEEKDAYS_UZ[today.weekday()]
        items = [e for e in result["events"] if e["day_name"] == day_name]
        return {"mode": "weekly", "exact": False, "events": items}
    return result


def select_week(result: dict, today: date) -> dict:
    mode = result.get("mode")
    if mode == "dated":
        start, end = week_bounds(today)
        items = [
            e for e in result["events"]
            if e["date"] and start.isoformat() <= e["date"] <= end.isoformat()
        ]
        return {"mode": "dated", "exact": True, "events": items}
    if mode == "weekly":
        return {"mode": "weekly", "exact": False, "events": result["events"]}
    return result
