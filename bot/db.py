"""PostgreSQL qatlami (asyncpg bilan, connection pool orqali).

Har bir foydalanuvchi chat_id bilan aniqlanadi va barcha so'rovlar shu
chat_id bo'yicha filtrlanadi — shuning uchun bir nechta foydalanuvchi bir
vaqtda ishlatganda ma'lumotlar bir-biriga aralashmaydi. Passport/PINFL va LMS
sessiyasi (cookie) faqat shifrlangan holatda saqlanadi (bot.crypto orqali).

``run(fn, *args)`` — chaqiruvchi kod (handlers/jobs) tomonidan ishlatiladigan
yagona kirish nuqtasi; bu funksiyalar allaqachon asinxron bo'lgani uchun u
shunchaki ularni kutib turadi (avvalgi SQLite versiyasida thread-pool kerak
edi, endi kerak emas — interfeys esa o'zgarmadi).
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any, Iterable

import asyncpg

from .config import DATABASE_URL, DB_POOL_MAX_SIZE, DB_POOL_MIN_SIZE

_pool: asyncpg.Pool | None = None


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


async def init_pool() -> None:
    global _pool
    if _pool is None:
        _pool = await asyncpg.create_pool(
            dsn=DATABASE_URL,
            min_size=DB_POOL_MIN_SIZE,
            max_size=DB_POOL_MAX_SIZE,
            max_inactive_connection_lifetime=300,
            command_timeout=60,
        )


async def _get_pool() -> asyncpg.Pool:
    if _pool is None:
        await init_pool()
    return _pool


SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    chat_id BIGINT PRIMARY KEY,
    full_name TEXT,
    passport_enc BYTEA,
    pin_enc BYTEA,
    session_enc BYTEA,
    session_valid BOOLEAN NOT NULL DEFAULT FALSE,
    notifications_enabled BOOLEAN NOT NULL DEFAULT FALSE,
    selected_semester_id TEXT,
    daily_notify_hour INTEGER NOT NULL DEFAULT 6,
    daily_notify_minute INTEGER NOT NULL DEFAULT 30,
    before_class_minutes INTEGER NOT NULL DEFAULT 15,
    last_daily_sent TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS subjects (
    chat_id BIGINT NOT NULL,
    course_id TEXT NOT NULL,
    subject TEXT,
    teachers TEXT,
    streams TEXT,
    attendance_summary INTEGER,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (chat_id, course_id)
);

CREATE TABLE IF NOT EXISTS activity_log (
    id BIGSERIAL PRIMARY KEY,
    chat_id BIGINT NOT NULL,
    action TEXT NOT NULL,
    detail TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS schedule_events (
    chat_id BIGINT NOT NULL,
    event_date TEXT NOT NULL DEFAULT '',
    day_name TEXT,
    time_text TEXT NOT NULL DEFAULT '',
    subject TEXT NOT NULL DEFAULT '',
    room TEXT,
    color TEXT,
    week_type TEXT,
    raw_text TEXT NOT NULL DEFAULT '',
    notified_before BOOLEAN NOT NULL DEFAULT FALSE,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (chat_id, event_date, time_text, subject, raw_text)
);

CREATE TABLE IF NOT EXISTS nb_items (
    chat_id BIGINT NOT NULL,
    item_key TEXT NOT NULL,
    subject TEXT,
    payload_json TEXT,
    notified BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TEXT NOT NULL,
    PRIMARY KEY (chat_id, item_key)
);

CREATE TABLE IF NOT EXISTS tasks (
    chat_id BIGINT NOT NULL,
    task_key TEXT NOT NULL,
    course_id TEXT,
    subject TEXT,
    kind TEXT,
    title TEXT,
    payload_json TEXT,
    grade TEXT,
    notified BOOLEAN NOT NULL DEFAULT FALSE,
    grade_notified BOOLEAN NOT NULL DEFAULT FALSE,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (chat_id, task_key)
);

CREATE TABLE IF NOT EXISTS topics (
    chat_id BIGINT NOT NULL,
    course_id TEXT NOT NULL,
    position INTEGER NOT NULL,
    kind TEXT,
    number TEXT,
    title TEXT,
    date_text TEXT,
    resources_json TEXT,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (chat_id, course_id, position)
);
"""


_MIGRATIONS = [
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS daily_notify_hour INTEGER NOT NULL DEFAULT 6",
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS daily_notify_minute INTEGER NOT NULL DEFAULT 30",
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS before_class_minutes INTEGER NOT NULL DEFAULT 15",
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS last_daily_sent TEXT",
    "ALTER TABLE schedule_events ADD COLUMN IF NOT EXISTS notified_before BOOLEAN NOT NULL DEFAULT FALSE",
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS username TEXT",
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS last_evening_sent TEXT",
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS last_lms_sync TEXT",
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS onboarded BOOLEAN NOT NULL DEFAULT FALSE",
    "ALTER TABLE tasks ADD COLUMN IF NOT EXISTS submitted BOOLEAN NOT NULL DEFAULT FALSE",
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS student_info_json TEXT",
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS session_saved_at TEXT",
    """
    CREATE TABLE IF NOT EXISTS admins (
        chat_id BIGINT PRIMARY KEY,
        added_by BIGINT,
        added_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS schedule_cache (
        owner_id BIGINT PRIMARY KEY,
        events_json TEXT NOT NULL,
        fingerprint TEXT NOT NULL,
        updated_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS bot_settings (
        key TEXT PRIMARY KEY,
        value TEXT
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS sent_notifications (
        chat_id BIGINT NOT NULL,
        notif_key TEXT NOT NULL,
        created_at TEXT NOT NULL,
        PRIMARY KEY (chat_id, notif_key)
    )
    """,
    # Ko'p foydalanuvchida tez ishlashi uchun indekslar
    "CREATE INDEX IF NOT EXISTS idx_sent_notifications_created ON sent_notifications (created_at)",
    "CREATE INDEX IF NOT EXISTS idx_activity_log_chat ON activity_log (chat_id)",
    "CREATE INDEX IF NOT EXISTS idx_users_notif ON users (notifications_enabled) WHERE notifications_enabled",
    "CREATE INDEX IF NOT EXISTS idx_users_session ON users (session_valid) WHERE session_valid",
    "CREATE INDEX IF NOT EXISTS idx_nb_items_subject ON nb_items (chat_id, subject)",
    "CREATE INDEX IF NOT EXISTS idx_tasks_course ON tasks (chat_id, course_id)",
]


async def init_db() -> None:
    pool = await _get_pool()
    async with pool.acquire() as conn:
        await conn.execute(SCHEMA)
        for statement in _MIGRATIONS:
            await conn.execute(statement)


async def _ensure_user(conn: asyncpg.Connection, chat_id: int) -> None:
    now = _now()
    await conn.execute(
        """
        INSERT INTO users (chat_id, created_at, updated_at)
        VALUES ($1, $2, $2)
        ON CONFLICT (chat_id) DO NOTHING
        """,
        chat_id, now,
    )


async def get_user(chat_id: int) -> asyncpg.Record | None:
    pool = await _get_pool()
    async with pool.acquire() as conn:
        # Avval faqat o'qiymiz (eng ko'p uchraydigan holat) — yozuv faqat
        # yangi foydalanuvchida bo'ladi.
        row = await conn.fetchrow("SELECT * FROM users WHERE chat_id = $1", chat_id)
        if row is not None:
            return row
        await _ensure_user(conn, chat_id)
        return await conn.fetchrow("SELECT * FROM users WHERE chat_id = $1", chat_id)


async def set_full_name(chat_id: int, full_name: str) -> None:
    pool = await _get_pool()
    async with pool.acquire() as conn:
        await _ensure_user(conn, chat_id)
        await conn.execute(
            "UPDATE users SET full_name = $1, updated_at = $2 WHERE chat_id = $3",
            full_name, _now(), chat_id,
        )


async def set_semester(chat_id: int, semester_id: str | None) -> None:
    """None = avtomatik (joriy/eng yangi) davrga qaytarish."""
    pool = await _get_pool()
    async with pool.acquire() as conn:
        await _ensure_user(conn, chat_id)
        await conn.execute(
            "UPDATE users SET selected_semester_id = $1, updated_at = $2 WHERE chat_id = $3",
            semester_id, _now(), chat_id,
        )


async def set_daily_notify_time(chat_id: int, hour: int, minute: int) -> None:
    pool = await _get_pool()
    async with pool.acquire() as conn:
        await _ensure_user(conn, chat_id)
        await conn.execute(
            "UPDATE users SET daily_notify_hour = $1, daily_notify_minute = $2, updated_at = $3 WHERE chat_id = $4",
            hour, minute, _now(), chat_id,
        )


async def set_before_class_minutes(chat_id: int, minutes: int) -> None:
    pool = await _get_pool()
    async with pool.acquire() as conn:
        await _ensure_user(conn, chat_id)
        await conn.execute(
            "UPDATE users SET before_class_minutes = $1, updated_at = $2 WHERE chat_id = $3",
            minutes, _now(), chat_id,
        )


async def set_last_daily_sent(chat_id: int, date_str: str) -> None:
    pool = await _get_pool()
    async with pool.acquire() as conn:
        await conn.execute(
            "UPDATE users SET last_daily_sent = $1 WHERE chat_id = $2",
            date_str, chat_id,
        )


async def get_pending_schedule_reminders(chat_id: int, event_date: str) -> list[asyncpg.Record]:
    pool = await _get_pool()
    async with pool.acquire() as conn:
        return await conn.fetch(
            """
            SELECT * FROM schedule_events
            WHERE chat_id = $1 AND event_date = $2 AND notified_before = FALSE
            ORDER BY time_text
            """,
            chat_id, event_date,
        )


async def mark_schedule_notified(chat_id: int, event_date: str, time_text: str, subject: str, raw_text: str) -> None:
    pool = await _get_pool()
    async with pool.acquire() as conn:
        await conn.execute(
            """
            UPDATE schedule_events SET notified_before = TRUE
            WHERE chat_id = $1 AND event_date = $2 AND time_text = $3 AND subject = $4 AND raw_text = $5
            """,
            chat_id, event_date, time_text, subject, raw_text,
        )


async def save_credentials(chat_id: int, passport_enc: bytes, pin_enc: bytes) -> None:
    pool = await _get_pool()
    async with pool.acquire() as conn:
        await _ensure_user(conn, chat_id)
        await conn.execute(
            """
            UPDATE users
            SET passport_enc = $1, pin_enc = $2, updated_at = $3
            WHERE chat_id = $4
            """,
            passport_enc, pin_enc, _now(), chat_id,
        )


async def clear_credentials(chat_id: int) -> None:
    pool = await _get_pool()
    async with pool.acquire() as conn:
        await conn.execute(
            """
            UPDATE users SET passport_enc = NULL, pin_enc = NULL, updated_at = $1
            WHERE chat_id = $2
            """,
            _now(), chat_id,
        )


async def save_session(chat_id: int, session_enc: bytes) -> None:
    pool = await _get_pool()
    async with pool.acquire() as conn:
        await _ensure_user(conn, chat_id)
        await conn.execute(
            """
            UPDATE users
            SET session_enc = $1, session_valid = TRUE, updated_at = $2, session_saved_at = $2
            WHERE chat_id = $3
            """,
            session_enc, _now(), chat_id,
        )


async def invalidate_session(chat_id: int) -> None:
    pool = await _get_pool()
    async with pool.acquire() as conn:
        await conn.execute(
            "UPDATE users SET session_valid = FALSE, updated_at = $1 WHERE chat_id = $2",
            _now(), chat_id,
        )


async def logout(chat_id: int) -> None:
    pool = await _get_pool()
    async with pool.acquire() as conn:
        await conn.execute(
            "UPDATE users SET session_enc = NULL, session_valid = FALSE, updated_at = $1 WHERE chat_id = $2",
            _now(), chat_id,
        )


async def set_notifications(chat_id: int, enabled: bool) -> None:
    pool = await _get_pool()
    async with pool.acquire() as conn:
        await _ensure_user(conn, chat_id)
        await conn.execute(
            "UPDATE users SET notifications_enabled = $1, updated_at = $2 WHERE chat_id = $3",
            enabled, _now(), chat_id,
        )


async def all_users_with_credentials() -> list[asyncpg.Record]:
    pool = await _get_pool()
    async with pool.acquire() as conn:
        return await conn.fetch(
            "SELECT * FROM users WHERE passport_enc IS NOT NULL AND pin_enc IS NOT NULL"
        )


async def all_users_with_valid_session() -> list[asyncpg.Record]:
    pool = await _get_pool()
    async with pool.acquire() as conn:
        return await conn.fetch("SELECT * FROM users WHERE session_valid = TRUE")


async def log_activity(chat_id: int, action: str, detail: str = "") -> None:
    pool = await _get_pool()
    async with pool.acquire() as conn:
        await conn.execute(
            "INSERT INTO activity_log (chat_id, action, detail, created_at) VALUES ($1, $2, $3, $4)",
            chat_id, action, detail, _now(),
        )


async def replace_schedule_events(chat_id: int, events: Iterable[dict]) -> None:
    events = list(events)
    pool = await _get_pool()
    now = _now()
    async with pool.acquire() as conn, conn.transaction():
        await conn.execute("DELETE FROM schedule_events WHERE chat_id = $1", chat_id)
        if events:
            await conn.executemany(
                """
                INSERT INTO schedule_events
                    (chat_id, event_date, day_name, time_text, subject, room, color, week_type, raw_text, updated_at)
                VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10)
                """,
                [
                    (
                        chat_id,
                        e.get("date", ""),
                        e.get("day_name", ""),
                        e.get("time", ""),
                        e.get("subject", ""),
                        e.get("room", ""),
                        e.get("color", ""),
                        e.get("week_type", ""),
                        e.get("raw_text", ""),
                        now,
                    )
                    for e in events
                ],
            )


async def get_schedule_events(chat_id: int) -> list[asyncpg.Record]:
    pool = await _get_pool()
    async with pool.acquire() as conn:
        return await conn.fetch(
            "SELECT * FROM schedule_events WHERE chat_id = $1 ORDER BY event_date, time_text",
            chat_id,
        )


async def get_schedule_updated_at(chat_id: int) -> str | None:
    pool = await _get_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT updated_at FROM schedule_events WHERE chat_id = $1 ORDER BY updated_at DESC LIMIT 1",
            chat_id,
        )
        return row["updated_at"] if row else None


async def replace_subjects(chat_id: int, subjects: Iterable[dict]) -> None:
    subjects = list(subjects)
    pool = await _get_pool()
    now = _now()
    async with pool.acquire() as conn, conn.transaction():
        await conn.execute("DELETE FROM subjects WHERE chat_id = $1", chat_id)
        if subjects:
            await conn.executemany(
                """
                INSERT INTO subjects
                    (chat_id, course_id, subject, teachers, streams, attendance_summary, updated_at)
                VALUES ($1, $2, $3, $4, $5, $6, $7)
                """,
                [
                    (
                        chat_id,
                        s["course_id"],
                        s.get("subject", ""),
                        s.get("teachers", ""),
                        s.get("streams", ""),
                        s.get("attendance_summary", 0),
                        now,
                    )
                    for s in subjects
                ],
            )


async def get_subjects(chat_id: int) -> list[asyncpg.Record]:
    pool = await _get_pool()
    async with pool.acquire() as conn:
        return await conn.fetch("SELECT * FROM subjects WHERE chat_id = $1 ORDER BY subject", chat_id)


async def replace_topics(chat_id: int, topics: Iterable[dict]) -> None:
    """Barcha fanlar bo'yicha reja/mavzular ro'yxatini almashtiradi.

    Har bir ``topic`` dict quyidagilarni o'z ichiga oladi: course_id, position
    (fan ichidagi tartib raqami, 0 dan boshlab), kind, number, title, date,
    resources (list[{"name","url"}]).
    """
    topics = list(topics)
    pool = await _get_pool()
    now = _now()
    async with pool.acquire() as conn, conn.transaction():
        await conn.execute("DELETE FROM topics WHERE chat_id = $1", chat_id)
        if topics:
            await conn.executemany(
                """
                INSERT INTO topics
                    (chat_id, course_id, position, kind, number, title, date_text, resources_json, updated_at)
                VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9)
                """,
                [
                    (
                        chat_id,
                        t["course_id"],
                        t["position"],
                        t.get("kind", ""),
                        t.get("number", ""),
                        t.get("title", ""),
                        t.get("date", ""),
                        json.dumps(t.get("resources", []), ensure_ascii=False),
                        now,
                    )
                    for t in topics
                ],
            )


async def get_topics(chat_id: int, course_id: str) -> list[asyncpg.Record]:
    pool = await _get_pool()
    async with pool.acquire() as conn:
        return await conn.fetch(
            "SELECT * FROM topics WHERE chat_id = $1 AND course_id = $2 ORDER BY position",
            chat_id, course_id,
        )


async def get_topic(chat_id: int, course_id: str, position: int) -> asyncpg.Record | None:
    pool = await _get_pool()
    async with pool.acquire() as conn:
        return await conn.fetchrow(
            "SELECT * FROM topics WHERE chat_id = $1 AND course_id = $2 AND position = $3",
            chat_id, course_id, position,
        )


async def upsert_nb_items(chat_id: int, items: Iterable[dict], prune: bool = False) -> list[dict]:
    """Yangi NB yozuvlarini saqlaydi, avval ko'rilmagan (yangi) larni qaytaradi.

    ``prune=True`` (davomat ro'yxati TUIT'dan muvaffaqiyatli olinganda) —
    TUIT'da endi yo'q NB'lar (sababli deb o'chirilgan, eski formatdagi
    dublikat kalitlar va h.k.) bazadan ham o'chiriladi, aks holda NB soni
    haqiqiydan ko'p chiqadi.
    """
    items = list(items)
    if prune:
        pool = await _get_pool()
        async with pool.acquire() as conn:
            await conn.execute(
                "DELETE FROM nb_items WHERE chat_id = $1 AND NOT (item_key = ANY($2::text[]))",
                chat_id, [i["item_key"] for i in items],
            )
    new_items: list[dict] = []
    pool = await _get_pool()
    now = _now()
    async with pool.acquire() as conn, conn.transaction():
        # Birinchi sinxronizatsiyada barcha eski NB'lar "yangi" deb spam
        # qilinmasin — faqat keyingi o'zgarishlar xabar qilinadi.
        initial = not await conn.fetchval(
            "SELECT 1 FROM nb_items WHERE chat_id = $1 LIMIT 1", chat_id
        )
        for item in items:
            exists = await conn.fetchval(
                "SELECT 1 FROM nb_items WHERE chat_id = $1 AND item_key = $2",
                chat_id, item["item_key"],
            )
            if exists is None and not initial:
                new_items.append(item)
            await conn.execute(
                """
                INSERT INTO nb_items (chat_id, item_key, subject, payload_json, created_at)
                VALUES ($1, $2, $3, $4, $5)
                ON CONFLICT (chat_id, item_key) DO UPDATE SET
                    subject = EXCLUDED.subject,
                    payload_json = EXCLUDED.payload_json
                """,
                chat_id, item["item_key"], item.get("subject", ""), item["payload_json"], now,
            )
    return new_items


async def get_nb_items(chat_id: int, subject: str | None = None) -> list[asyncpg.Record]:
    pool = await _get_pool()
    async with pool.acquire() as conn:
        if subject is None:
            return await conn.fetch(
                "SELECT * FROM nb_items WHERE chat_id = $1 ORDER BY created_at DESC", chat_id
            )
        return await conn.fetch(
            "SELECT * FROM nb_items WHERE chat_id = $1 AND subject = $2 ORDER BY created_at DESC",
            chat_id, subject,
        )


async def upsert_tasks(
    chat_id: int, tasks: Iterable[dict], ok_course_ids: set[str] | None = None
) -> dict[str, Any]:
    """Vazifalarni saqlaydi va o'zgarishlarni qaytaradi:
    {"new": [...], "graded": [...], "submitted": [...], "initial": bool}.

    - Kalit (task_key) baho/fayldan MUSTAQIL — shuning uchun o'qituvchi baho
      qo'yganda vazifa "yangi" deb hisoblanmaydi (eski xato).
    - ``ok_course_ids`` — sahifasi muvaffaqiyatli o'qilgan fanlar; faqat
      shularda TUIT'dan o'chirilgan vazifalar bazadan ham o'chiriladi.
    - Birinchi sinxronizatsiyada (yoki eski formatdagi kalitlardan
      ko'chishda) "initial"=True — hech qanday xabar yuborilmasligi kerak.
    """
    tasks = list(tasks)
    result: dict[str, Any] = {"new": [], "graded": [], "submitted": [], "initial": False}
    pool = await _get_pool()
    now = _now()
    async with pool.acquire() as conn, conn.transaction():
        rows = await conn.fetch(
            "SELECT task_key, course_id, grade, submitted FROM tasks WHERE chat_id = $1", chat_id
        )
        existing = {r["task_key"]: r for r in rows}
        legacy = [k for k in existing if not k.startswith("v2:")]
        if not existing or legacy:
            result["initial"] = True
        if legacy:
            await conn.execute(
                "DELETE FROM tasks WHERE chat_id = $1 AND task_key NOT LIKE 'v2:%'", chat_id
            )
            for k in legacy:
                existing.pop(k, None)

        seen: set[str] = set()
        for task in tasks:
            key = task["task_key"]
            if key in seen:
                continue
            seen.add(key)
            grade = task.get("grade") or ""
            submitted = bool(task.get("submitted"))
            old = existing.get(key)
            if old is None:
                result["new"].append(task)
            elif grade and grade != (old["grade"] or ""):
                result["graded"].append(task)
            elif submitted and not old["submitted"]:
                result["submitted"].append(task)
            await conn.execute(
                """
                INSERT INTO tasks (chat_id, task_key, course_id, subject, kind, title, payload_json,
                                   grade, submitted, updated_at)
                VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10)
                ON CONFLICT (chat_id, task_key) DO UPDATE SET
                    course_id = EXCLUDED.course_id,
                    subject = EXCLUDED.subject,
                    kind = EXCLUDED.kind,
                    title = EXCLUDED.title,
                    payload_json = EXCLUDED.payload_json,
                    grade = EXCLUDED.grade,
                    submitted = EXCLUDED.submitted,
                    updated_at = EXCLUDED.updated_at
                """,
                chat_id, key, task.get("course_id", ""), task.get("subject", ""),
                task.get("kind", ""), task.get("title", ""), task["payload_json"],
                grade, submitted, now,
            )

        if ok_course_ids:
            stale = [
                k for k, r in existing.items()
                if k not in seen and (r["course_id"] or "") in ok_course_ids
            ]
            if stale:
                await conn.execute(
                    "DELETE FROM tasks WHERE chat_id = $1 AND task_key = ANY($2::text[])",
                    chat_id, stale,
                )
    return result


async def get_tasks_by_course(chat_id: int, course_id: str) -> list[asyncpg.Record]:
    pool = await _get_pool()
    async with pool.acquire() as conn:
        return await conn.fetch(
            "SELECT * FROM tasks WHERE chat_id = $1 AND course_id = $2 ORDER BY kind, task_key",
            chat_id, course_id,
        )


async def get_tasks(chat_id: int, subject: str | None = None) -> list[asyncpg.Record]:
    pool = await _get_pool()
    async with pool.acquire() as conn:
        if subject is None:
            return await conn.fetch("SELECT * FROM tasks WHERE chat_id = $1 ORDER BY subject", chat_id)
        return await conn.fetch(
            "SELECT * FROM tasks WHERE chat_id = $1 AND subject = $2 ORDER BY kind, title",
            chat_id, subject,
        )


# ---------------------------------------------------------------- foydalanuvchi

async def set_profile(chat_id: int, full_name: str, username: str | None) -> None:
    pool = await _get_pool()
    async with pool.acquire() as conn:
        await _ensure_user(conn, chat_id)
        await conn.execute(
            "UPDATE users SET full_name = $1, username = $2, updated_at = $3 WHERE chat_id = $4",
            full_name, username, _now(), chat_id,
        )


async def onboard_user(chat_id: int) -> bool:
    """Birinchi /start'da xabarnomani yoqadi. Yangi foydalanuvchi bo'lsa True."""
    pool = await _get_pool()
    async with pool.acquire() as conn:
        await _ensure_user(conn, chat_id)
        row = await conn.fetchrow(
            """
            UPDATE users SET onboarded = TRUE, notifications_enabled = TRUE, updated_at = $1
            WHERE chat_id = $2 AND onboarded = FALSE
            RETURNING chat_id
            """,
            _now(), chat_id,
        )
        return row is not None


async def all_users() -> list[asyncpg.Record]:
    pool = await _get_pool()
    async with pool.acquire() as conn:
        return await conn.fetch("SELECT * FROM users")


async def set_last_evening_sent(chat_id: int, date_str: str) -> None:
    pool = await _get_pool()
    async with pool.acquire() as conn:
        await conn.execute(
            "UPDATE users SET last_evening_sent = $1 WHERE chat_id = $2", date_str, chat_id
        )


async def set_last_lms_sync(chat_id: int) -> None:
    pool = await _get_pool()
    async with pool.acquire() as conn:
        await conn.execute(
            "UPDATE users SET last_lms_sync = $1 WHERE chat_id = $2", _now(), chat_id
        )


async def save_student_info(chat_id: int, info_json: str) -> None:
    pool = await _get_pool()
    async with pool.acquire() as conn:
        await conn.execute(
            "UPDATE users SET student_info_json = $1, updated_at = $2 WHERE chat_id = $3",
            info_json, _now(), chat_id,
        )


async def get_student_info(chat_id: int) -> dict | None:
    pool = await _get_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow("SELECT student_info_json FROM users WHERE chat_id = $1", chat_id)
        if row and row["student_info_json"]:
            try:
                return json.loads(row["student_info_json"])
            except (TypeError, ValueError):
                return None
        return None


# ---------------------------------------------------------------- adminlar

async def list_admins() -> list[asyncpg.Record]:
    pool = await _get_pool()
    async with pool.acquire() as conn:
        return await conn.fetch(
            """
            SELECT a.chat_id, a.added_at, u.full_name, u.username
            FROM admins a LEFT JOIN users u ON u.chat_id = a.chat_id
            ORDER BY a.added_at
            """
        )


async def admin_ids() -> set[int]:
    pool = await _get_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch("SELECT chat_id FROM admins")
    return {r["chat_id"] for r in rows}


async def add_admin(chat_id: int, added_by: int) -> bool:
    pool = await _get_pool()
    async with pool.acquire() as conn:
        await _ensure_user(conn, chat_id)
        row = await conn.fetchrow(
            """
            INSERT INTO admins (chat_id, added_by, added_at) VALUES ($1, $2, $3)
            ON CONFLICT (chat_id) DO NOTHING RETURNING chat_id
            """,
            chat_id, added_by, _now(),
        )
        return row is not None


async def remove_admin(chat_id: int) -> None:
    pool = await _get_pool()
    async with pool.acquire() as conn:
        await conn.execute("DELETE FROM admins WHERE chat_id = $1", chat_id)


# ---------------------------------------------------------------- jadval keshi

# Jadval keshi xotirada ham saqlanadi: har minutlik xabarnoma va har
# "grafik" bosilishida katta JSON qayta o'qilib/parse qilinmaydi.
_schedule_mem: dict[int, dict | None] = {}
_settings_mem: dict[str, str | None] = {}


async def get_schedule_cache(owner_id: int) -> dict | None:
    if owner_id in _schedule_mem:
        return _schedule_mem[owner_id]
    pool = await _get_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow("SELECT * FROM schedule_cache WHERE owner_id = $1", owner_id)
    if row is None:
        return None
    try:
        events = json.loads(row["events_json"])
    except (TypeError, ValueError):
        events = []
    result = {"events": events, "fingerprint": row["fingerprint"], "updated_at": row["updated_at"]}
    _schedule_mem[owner_id] = result
    return result


async def save_schedule_cache(owner_id: int, events: list[dict], fingerprint: str) -> None:
    pool = await _get_pool()
    async with pool.acquire() as conn:
        await conn.execute(
            """
            INSERT INTO schedule_cache (owner_id, events_json, fingerprint, updated_at)
            VALUES ($1, $2, $3, $4)
            ON CONFLICT (owner_id) DO UPDATE SET
                events_json = EXCLUDED.events_json,
                fingerprint = EXCLUDED.fingerprint,
                updated_at = EXCLUDED.updated_at
            """,
            owner_id, json.dumps(events, ensure_ascii=False), fingerprint, _now(),
        )
    _schedule_mem[owner_id] = {"events": events, "fingerprint": fingerprint, "updated_at": _now()}


# ---------------------------------------------------------------- umumiy sozlamalar

async def get_setting(key: str, default: str | None = None) -> str | None:
    if key in _settings_mem:
        value = _settings_mem[key]
    else:
        pool = await _get_pool()
        async with pool.acquire() as conn:
            value = await conn.fetchval("SELECT value FROM bot_settings WHERE key = $1", key)
        _settings_mem[key] = value
    return default if value is None else value


async def set_setting(key: str, value: str) -> None:
    pool = await _get_pool()
    async with pool.acquire() as conn:
        await conn.execute(
            """
            INSERT INTO bot_settings (key, value) VALUES ($1, $2)
            ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value
            """,
            key, value,
        )
    _settings_mem[key] = value


# ---------------------------------------------------------------- xabar takrorlanmasligi

async def mark_sent_once(chat_id: int, notif_key: str) -> bool:
    """Xabar kaliti birinchi marta belgilansa True (ya'ni yuborish kerak)."""
    pool = await _get_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """
            INSERT INTO sent_notifications (chat_id, notif_key, created_at) VALUES ($1, $2, $3)
            ON CONFLICT DO NOTHING RETURNING chat_id
            """,
            chat_id, notif_key, _now(),
        )
        return row is not None


async def prune_sent_notifications(older_than_iso: str) -> None:
    pool = await _get_pool()
    async with pool.acquire() as conn:
        await conn.execute("DELETE FROM sent_notifications WHERE created_at < $1", older_than_iso)


async def run(fn, *args: Any, **kwargs: Any) -> Any:
    """Chaqiruvchi kod bilan moslik uchun qoldirilgan wrapper (fn allaqachon async)."""
    return await fn(*args, **kwargs)
