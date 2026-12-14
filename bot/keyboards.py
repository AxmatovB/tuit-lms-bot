from __future__ import annotations

import re

from telegram import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    KeyboardButtonRequestUsers,
    ReplyKeyboardMarkup,
)
from telegram.constants import KeyboardButtonStyle
from telegram.ext import filters

# Tugma ranglari (Bot API 9.4+): ko'k / yashil / qizil. Eski Telegram
# ilovalarida shunchaki oddiy tugma bo'lib ko'rinadi.
PRIMARY = KeyboardButtonStyle.PRIMARY
SUCCESS = KeyboardButtonStyle.SUCCESS
DANGER = KeyboardButtonStyle.DANGER

BTN_SCHEDULE = "📅 Dars jadvali"
BTN_SUBJECTS = "📚 Fanlarim"
BTN_NB = "📝 NB larim"
BTN_TASKS = "📄 Mustaqil ishlar"
BTN_NOTIFY = "🔔 Xabarnoma"
BTN_SETTINGS = "⚙️ Sozlamalar"
BTN_INFO = "ℹ️ Ma'lumotlarim"

BTN_BACK = "⬅️ Orqaga"
BTN_CREDENTIALS_NEW = "🆔 ID / PINFL kiritish"
BTN_CREDENTIALS_CHANGE = "🔁 ID / PINFL almashtirish"
BTN_LOGIN = "🔐 Login (OneID)"
BTN_LOGOUT = "🚪 Chiqish"
BTN_PERIOD = "🗓 Davr"
BTN_TIME_SETTINGS = "⏰ Vaqt sozlamalari"
BTN_ADMINS = "👑 Adminlar"

# Oddiy foydalanuvchi menyusi
BTN_FULL_SCHEDULE = "🗓 To'liq grafik"
BTN_NOTIFY_OFF = "🔕 Xabarnomani o'chirish"
BTN_NOTIFY_ON = "🔔 Xabarnomani yoqish"
BTN_CANCEL = "❌ Bekor qilish"

MAIN_MENU_LABELS = {
    BTN_SCHEDULE, BTN_SUBJECTS, BTN_NB, BTN_TASKS, BTN_NOTIFY, BTN_SETTINGS, BTN_ADMINS, BTN_INFO,
}
PUBLIC_MENU_LABELS = {BTN_FULL_SCHEDULE, BTN_NOTIFY_OFF, BTN_NOTIFY_ON}
SETTINGS_MENU_LABELS = {
    BTN_CREDENTIALS_NEW, BTN_CREDENTIALS_CHANGE, BTN_LOGIN, BTN_LOGOUT,
    BTN_PERIOD, BTN_TIME_SETTINGS, BTN_BACK, BTN_CANCEL,
}
ALL_MENU_LABELS = MAIN_MENU_LABELS | SETTINGS_MENU_LABELS | PUBLIC_MENU_LABELS


def exact_filter(label: str) -> filters.Regex:
    """Tugma matnini so'zma-so'z moslashtiradi.

    Ba'zi tugma nomlarida "(" kabi regex maxsus belgilari bor (masalan
    "Login (OneID)") — re.escape qilinmasa filter hech qachon mos kelmaydi.
    """
    return filters.Regex(f"^{re.escape(label)}$")


def menu_button_filter() -> filters.Regex:
    """Har qanday menyu tugmasi matniga mos keladi.

    Suhbat (ConversationHandler) holatlarida ishlatiladi, shunda foydalanuvchi
    passport/PIN o'rniga menyu tugmasini bossa, u matn sifatida yutilib
    qolmaydi.
    """
    pattern = "|".join(re.escape(label) for label in ALL_MENU_LABELS)
    return filters.Regex(f"^({pattern})$")


def main_menu_keyboard(super_admin: bool = False) -> ReplyKeyboardMarkup:
    """Admin menyusi (to'liq imkoniyatlar)."""
    rows = [
        [BTN_SCHEDULE, BTN_SUBJECTS],
        [BTN_NB, BTN_TASKS],
        [BTN_NOTIFY, BTN_SETTINGS],
    ]
    if super_admin:
        rows.append([BTN_INFO, BTN_ADMINS])
    else:
        rows.append([BTN_INFO])
    return ReplyKeyboardMarkup(rows, resize_keyboard=True, input_field_placeholder="Bo'limni tanlang 👇")


def public_menu_keyboard(notifications_enabled: bool) -> ReplyKeyboardMarkup:
    """Oddiy foydalanuvchi menyusi: faqat grafik va xabarnoma."""
    toggle = BTN_NOTIFY_OFF if notifications_enabled else BTN_NOTIFY_ON
    return ReplyKeyboardMarkup(
        [[BTN_FULL_SCHEDULE], [toggle]],
        resize_keyboard=True,
        input_field_placeholder="Pastdagi tugmalardan birini tanlang 👇",
    )


def admin_add_keyboard() -> ReplyKeyboardMarkup:
    """Kontaktlar ichidan foydalanuvchini tanlash tugmasi (Telegram
    ``request_users``) — chat ID'ni qo'lda qidirish shart emas."""
    return ReplyKeyboardMarkup(
        [
            [KeyboardButton(
                "👤 Foydalanuvchini tanlash",
                request_users=KeyboardButtonRequestUsers(request_id=1, user_is_bot=False, max_quantity=1),
                style=PRIMARY,
            )],
            [KeyboardButton(BTN_CANCEL, style=DANGER)],
        ],
        resize_keyboard=True,
        one_time_keyboard=True,
    )


def admins_keyboard(admins: list[dict]) -> InlineKeyboardMarkup:
    rows = []
    for a in admins:
        name = a.get("full_name") or (f"@{a['username']}" if a.get("username") else str(a["chat_id"]))
        rows.append([InlineKeyboardButton(f"❌ {name[:40]}", callback_data=f"adm:del:{a['chat_id']}")])
    rows.append([InlineKeyboardButton("➕ Admin qo'shish", callback_data="adm:add", style=SUCCESS)])
    return InlineKeyboardMarkup(rows)


def admin_remove_confirm_keyboard(chat_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([[
        InlineKeyboardButton("🗑 Ha, o'chirish", callback_data=f"adm:rm:{chat_id}", style=DANGER),
        InlineKeyboardButton("⬅️ Yo'q", callback_data="adm:list"),
    ]])


def week_nav_keyboard(offset: int) -> InlineKeyboardMarkup:
    """To'liq grafik: joriy/keyingi hafta orasida almashish."""
    if offset <= 0:
        btn = InlineKeyboardButton("Keyingi hafta ▶️", callback_data="week:1", style=PRIMARY)
    else:
        btn = InlineKeyboardButton("◀️ Joriy hafta", callback_data="week:0", style=PRIMARY)
    return InlineKeyboardMarkup([[btn, InlineKeyboardButton("🔄", callback_data=f"week:{offset}:r")]])


def settings_menu_keyboard(has_credentials: bool = False, has_session: bool = False) -> ReplyKeyboardMarkup:
    cred_label = BTN_CREDENTIALS_CHANGE if has_credentials else BTN_CREDENTIALS_NEW
    rows = [[cred_label], [BTN_PERIOD, BTN_TIME_SETTINGS]]
    # Kirgan bo'lsa — Chiqish, aks holda — Login.
    rows.append([
        KeyboardButton(BTN_LOGOUT, style=DANGER) if has_session else KeyboardButton(BTN_LOGIN, style=SUCCESS)
    ])
    rows.append([BTN_BACK])
    return ReplyKeyboardMarkup(rows, resize_keyboard=True, input_field_placeholder="Sozlamani tanlang 👇")


def guest_menu_keyboard() -> ReplyKeyboardMarkup:
    """Admin hali OneID orqali kirmagan — faqat Login tugmasi."""
    return ReplyKeyboardMarkup(
        [[KeyboardButton(BTN_LOGIN, style=SUCCESS)]], resize_keyboard=True,
        input_field_placeholder="Avval OneID orqali kiring 🔐"
    )


def login_methods_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("📷 QR kod orqali (eng tez)", callback_data="login:qr", style=PRIMARY)],
        [InlineKeyboardButton("🔑 Login va parol", callback_data="login:pw")],
        [InlineKeyboardButton("📱 Telefon raqam (SMS)", callback_data="login:phone")],
    ])


def cancel_reply_keyboard() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup([[KeyboardButton(BTN_CANCEL, style=DANGER)]], resize_keyboard=True)


def phone_entry_keyboard() -> ReplyKeyboardMarkup:
    """Telefon raqam so'ralganda: Telegram kontaktini ulashish yoki qo'lda yozish."""
    return ReplyKeyboardMarkup(
        [
            [KeyboardButton(
                "📱 Raqamimni ulashish",
                request_contact=True,
                style=PRIMARY,
            )],
            [KeyboardButton(BTN_CANCEL, style=DANGER)],
        ],
        resize_keyboard=True,
        one_time_keyboard=True,
        input_field_placeholder="Yoki raqamni qo'lda yozing: 90 123 45 67",
    )


DAILY_TIME_OPTIONS = ["06:00", "06:30", "07:00", "07:30", "08:00"]
BEFORE_CLASS_OPTIONS = [10, 15, 30, 45, 60]


def time_settings_keyboard(daily_time: str, before_minutes: int) -> InlineKeyboardMarkup:
    def mk(label: str, callback_data: str, active: bool) -> InlineKeyboardButton:
        return InlineKeyboardButton(
            ("✅ " if active else "") + label, callback_data=callback_data, style=SUCCESS if active else None
        )

    rows = [
        [mk(t, f"time:daily:{t}", t == daily_time) for t in DAILY_TIME_OPTIONS[:3]],
        [mk(t, f"time:daily:{t}", t == daily_time) for t in DAILY_TIME_OPTIONS[3:]],
        [mk(f"{m} daq.", f"time:before:{m}", m == before_minutes) for m in BEFORE_CLASS_OPTIONS[:3]],
        [mk(f"{m} daq.", f"time:before:{m}", m == before_minutes) for m in BEFORE_CLASS_OPTIONS[3:]],
        [mk("🔕 Eslatmani o'chirish", "time:before:0", before_minutes == 0)],
    ]
    return InlineKeyboardMarkup(rows)


def periods_keyboard(options: list[dict], current_id: str, override_id: str | None) -> InlineKeyboardMarkup:
    active = override_id or current_id
    rows = []
    for opt in options:
        is_active = opt["id"] == active
        mark = "✅ " if is_active else ""
        rows.append([InlineKeyboardButton(
            f"{mark}{opt['label']}", callback_data=f"period:{opt['id']}", style=SUCCESS if is_active else None
        )])
    if override_id:
        rows.append([InlineKeyboardButton("🆕 Joriy davrga qaytarish", callback_data="period:auto")])
    return InlineKeyboardMarkup(rows)


def schedule_range_keyboard(active: str | None = None) -> InlineKeyboardMarkup:
    """``active`` — hozir ko'rsatilayotgan oraliq (tugmasi rangli bo'ladi)."""
    def mk(label: str, kind: str) -> InlineKeyboardButton:
        return InlineKeyboardButton(
            label, callback_data=f"sched:{kind}", style=PRIMARY if kind == active else None
        )

    return InlineKeyboardMarkup([
        [mk("📆 Bugun", "today"), mk("🌙 Ertaga", "tomorrow")],
        [mk("🗓 Shu hafta", "week"), mk("▶️ Keyingi hafta", "next")],
    ])


def notifications_keyboard(enabled: bool) -> InlineKeyboardMarkup:
    label = "🔕 Xabarnomani o'chirish" if enabled else "🔔 Xabarnomani yoqish"
    return InlineKeyboardMarkup([[
        InlineKeyboardButton(label, callback_data="notif:toggle", style=DANGER if enabled else SUCCESS)
    ]])


def login_prompt_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([[InlineKeyboardButton("🔐 OneID orqali kirish", callback_data="login:start", style=PRIMARY)]])


def login_retry_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([[InlineKeyboardButton("🔄 Qayta urinish", callback_data="login:start", style=PRIMARY)]])


def subjects_keyboard(subjects: list[dict], prefix: str, counts: dict[str, str] | None = None,
                      styles: dict[str, str] | None = None) -> InlineKeyboardMarkup:
    """``styles`` — course_id -> tugma rangi (masalan NB chegarasidagi fan qizil)."""
    counts = counts or {}
    styles = styles or {}
    rows = []
    for s in subjects:
        course_id = s["course_id"]
        label = s["subject"]
        suffix = counts.get(course_id, "")
        text = f"{label} {suffix}".strip()
        rows.append([InlineKeyboardButton(
            text, callback_data=f"{prefix}:{course_id}", style=styles.get(course_id)
        )])
    return InlineKeyboardMarkup(rows) if rows else InlineKeyboardMarkup([])


def topics_keyboard(topics: list[dict], course_id: str) -> InlineKeyboardMarkup:
    rows = []
    for t in topics:
        label = f"{t.get('number') or t['position'] + 1}. {t.get('title') or 'Mavzu'}"
        count = t.get("resource_count", 0)
        if count:
            label += f" 📎{count}"
        rows.append([InlineKeyboardButton(label[:64], callback_data=f"topic:{course_id}:{t['position']}")])
    rows.append([InlineKeyboardButton("⬅️ Fanlar ro'yxati", callback_data="subj:list")])
    return InlineKeyboardMarkup(rows)


def resources_keyboard(resources: list[dict], course_id: str, position: int) -> InlineKeyboardMarkup:
    rows = []
    for i, r in enumerate(resources):
        name = r.get("name") or f"Fayl {i + 1}"
        rows.append([InlineKeyboardButton(f"📎 {name[:60]}", callback_data=f"file:{course_id}:{position}:{i}")])
    rows.append([InlineKeyboardButton("⬅️ Orqaga", callback_data=f"subj:{course_id}")])
    return InlineKeyboardMarkup(rows)


def back_keyboard(callback_data: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([[InlineKeyboardButton("⬅️ Orqaga", callback_data=callback_data)]])


def task_detail_keyboard(course_id: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([[
        InlineKeyboardButton("📤 Fayl yuklash", callback_data=f"taskup:{course_id}", style=SUCCESS),
        InlineKeyboardButton("🔄 Yangilash", callback_data=f"task:r:{course_id}"),
        InlineKeyboardButton("⬅️ Fanlar", callback_data="task:back"),
    ]])


def login_cancel_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([[InlineKeyboardButton("❌ Bekor qilish", callback_data="login:cancel", style=DANGER)]])


def subjects_numbered_keyboard(subjects: list[dict], prefix: str, cols: int = 5) -> InlineKeyboardMarkup:
    """Fanlar raqam bilan yonma-yon (5 ta ustun): [ 1 ] [ 2 ] [ 3 ] [ 4 ] [ 5 ]"""
    buttons = []
    for i, s in enumerate(subjects, 1):
        course_id = s["course_id"]
        buttons.append(InlineKeyboardButton(str(i), callback_data=f"{prefix}:{course_id}"))
    rows = [buttons[i:i + cols] for i in range(0, len(buttons), cols)]
    return InlineKeyboardMarkup(rows) if rows else InlineKeyboardMarkup([])


def task_upload_keyboard(course_id: str, task_key: str) -> InlineKeyboardMarkup:
    """Vazifaga fayl yuklash va orqaga tugmasi."""
    return InlineKeyboardMarkup([[
        InlineKeyboardButton("📤 Fayl yuklash", callback_data=f"taskup:{course_id}:{task_key}", style=SUCCESS),
        InlineKeyboardButton("🔄 Yangilash", callback_data=f"task:r:{course_id}"),
        InlineKeyboardButton("⬅️ Fanlar", callback_data="task:back"),
    ]])
