from __future__ import annotations

import os
from pathlib import Path
from zoneinfo import ZoneInfo

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

BOT_TOKEN = os.environ["BOT_TOKEN"]
APP_SECRET = os.environ["APP_SECRET"]
# Asosiy (super) admin — botning barcha imkoniyatlari + boshqa adminlarni
# qo'shish/o'chirish huquqi. Qo'shimcha adminlar bazadagi ``admins``
# jadvalida saqlanadi (bot ichidan 👑 Adminlar bo'limi orqali qo'shiladi).
# Qolgan barcha foydalanuvchilar "oddiy" rejimda ishlaydi: faqat dars
# jadvali va xabarnomalar. O'z Telegram ID'ingizni @userinfobot orqali bilasiz.
try:
    SUPER_ADMIN_ID = int(os.environ["SUPER_ADMIN_ID"])
except (KeyError, ValueError) as exc:  # pragma: no cover - konfiguratsiya xatosi
    raise RuntimeError(
        "SUPER_ADMIN_ID .env faylida ko'rsatilmagan yoki raqam emas "
        "(asosiy adminning Telegram chat ID'si)."
    ) from exc

DATA_DIR = BASE_DIR / "data"
DATA_DIR.mkdir(exist_ok=True)

DATABASE_URL = os.environ["DATABASE_URL"]
# Standart qiymatlar kichik (1-2GB atrofidagi) serverga mo'ljallangan —
# ko'proq foydalanuvchi/RAM bo'lgan serverga chiqarilganda .env orqali
# oshirish mumkin.
DB_POOL_MIN_SIZE = int(os.environ.get("DB_POOL_MIN_SIZE", "2"))
DB_POOL_MAX_SIZE = int(os.environ.get("DB_POOL_MAX_SIZE", "20"))

# BROWSER_POOL_SIZE — nechta doimiy Chromium jarayoni ochilishi (har biri
# ko'plab yengil context'larga xizmat qiladi, bot.browser_pool.py'ga qarang).
# Pul birinchi haqiqiy so'rovda (login/sinxronizatsiya) LAZY ravishda
# ko'tariladi — hech kim OneID orqali kirmagan bo'lsa, Chromium umuman
# ishga tushmaydi.
# SYNC_CONCURRENCY/SCHEDULE_CONCURRENCY — bir vaqtning o'zida nechta
# foydalanuvchi so'rovi parallel bajarilishi (semaphore chegarasi).
BROWSER_POOL_SIZE = int(os.environ.get("BROWSER_POOL_SIZE", "2"))
SYNC_CONCURRENCY = int(os.environ.get("SYNC_CONCURRENCY", "5"))
SCHEDULE_CONCURRENCY = int(os.environ.get("SCHEDULE_CONCURRENCY", "10"))

TIMEZONE = ZoneInfo("Asia/Tashkent")

# Dars jadvali (passport+PINFL) har necha soniyada qayta tekshiriladi —
# o'zgarish bo'lsa oddiy foydalanuvchilarga ham xabar boradi.
SCHEDULE_REFRESH_SECONDS = int(os.environ.get("SCHEDULE_REFRESH_SECONDS", str(20 * 60)))
# Adminlar uchun LMS (vazifa/NB/baho) fon sinxronizatsiyasi oralig'i.
# Qisqa oraliq: yangi vazifa/baho deyarli darhol keladi va TUIT sessiya
# cookie'si (~105 daqiqa sliding) doimo "band" turadi.
LMS_SYNC_SECONDS = int(os.environ.get("LMS_SYNC_SECONDS", "120"))
# Tugma bosilganda bazadagi ma'lumot shundan eski bo'lsa — jonli yangilanadi.
LMS_FRESH_SECONDS = int(os.environ.get("LMS_FRESH_SECONDS", "30"))
# ---- OneID QR login
# OneID har bir QR kodni faqat ~30 soniya amal qildiradi, keyin yangisini
# chiqaradi (yoki "yangilash" tugmasi paydo bo'ladi — bot uni o'zi bosadi).
# Shuning uchun foydalanuvchiga BITTA QR ning qolgan vaqti ko'rsatiladi va
# har yangi QR kelganda hisoblagich 0:30 dan qayta boshlanadi.
QR_LIFETIME_SECONDS = int(os.environ.get("QR_LIFETIME_SECONDS", "30"))
QR_POLL_SECONDS = 2
# Caption (qolgan vaqt) necha soniyada bir yangilanadi.
QR_CAPTION_EVERY_SECONDS = 5
# Butun QR login oynasi: shu vaqt ichida QR'lar avtomatik almashib turadi,
# keyin jarayon yopiladi (brauzer resursi bekorga band turmasin).
QR_SESSION_SECONDS = int(os.environ.get("QR_SESSION_SECONDS", str(5 * 60)))
# Login/parol va telefon+SMS suhbatining kutish chegarasi (kod kiritish uchun).
LOGIN_TIMEOUT_SECONDS = 5 * 60

# Oddiy foydalanuvchilar uchun qat'iy xabarnoma vaqtlari.
PUBLIC_MORNING_TIME = (6, 0)      # har kuni ertalab — bugungi darslar
PUBLIC_EVENING_TIME = (20, 0)     # kechqurun — ertangi darslar
PUBLIC_BEFORE_MINUTES = 60        # darsdan 1 soat oldin eslatma
MORNING_LATEST_HOUR = 12          # bot qayta ishga tushsa, eskirgan "xayrli tong" yuborilmasin

# Iliq stikerlar uchun to'plam nomi (t.me/addstickers/<nom>).
STICKER_SET = os.environ.get("STICKER_SET", "UtyaDuck")

LOGIN_URL = "https://lms.tuit.uz/auth/login"

# Health-check HTTP porti (Docker: 4013).
HEALTH_PORT = int(os.environ.get("HEALTH_PORT", "4013"))

