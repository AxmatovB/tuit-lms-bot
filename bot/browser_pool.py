"""Umumiy Playwright brauzer puli.

Avvalgi usulda har bir operatsiya (login, ma'lumot olish, fayl yuklash) uchun
alohida Chromium **jarayoni** ochilar edi — bu bir nechta foydalanuvchida
ishlaydi, lekin minglab foydalanuvchida serverning CPU/xotirasini tezda
tugatib qo'yadi (har bir brauzer jarayoni o'zi bir necha o'nlab MB xotira va
sezilarli ishga tushirish vaqtini talab qiladi).

Bu modul o'rniga bir nechta **doimiy** Chromium jarayonini (``BROWSER_POOL_SIZE``
ta) oldindan ochib qo'yadi. Har bir so'rov shulardan biridan faqat yengil,
to'liq izolyatsiyalangan ``BrowserContext`` oladi (xuddi alohida "profil" —
o'z cookie/sessiyasi bilan, boshqa foydalanuvchining ma'lumotidan butunlay
ajratilgan) va ishi tugagach shu context'ni yopadi, butun brauzerni emas.
Natijada minglab foydalanuvchi bir vaqtda ishlasa ham, faqat bir nechta og'ir
brauzer jarayoni ishlaydi, ularning ustida esa yengil context'lar navbat
bilan ochilib-yopilib turadi.
"""

from __future__ import annotations

import asyncio
import itertools
import time

from playwright.async_api import Browser, BrowserContext, Playwright, async_playwright

from .config import BROWSER_POOL_SIZE

IDLE_TIMEOUT_SECONDS = 5 * 60

# Kichik (RAM cheklangan) serverda Chromium'ning standart xotira sarfini
# kamaytiradigan bayroqlar — GPU/tovush/kengaytmalar/fon tarmoq faolligi
# kabi bizga kerak bo'lmagan narsalarni o'chiradi.
_LAUNCH_ARGS = [
    "--disable-dev-shm-usage",
    "--disable-gpu",
    "--no-zygote",
    "--disable-extensions",
    "--disable-background-networking",
    "--disable-default-apps",
    "--disable-sync",
    "--metrics-recording-only",
    "--mute-audio",
    "--no-first-run",
]

_playwright: Playwright | None = None
_browsers: list[Browser] = []
_lock = asyncio.Lock()
_counter = itertools.count()
_last_used: float = 0.0


async def start() -> None:
    """Pulni birinchi haqiqiy so'rovda (lazy) ko'taradi — hech kim OneID
    orqali kirmagan/sinxronizatsiya bo'lmagan bo'lsa, Chromium umuman
    ishga tushmaydi."""
    global _playwright, _browsers
    if _browsers:
        return
    async with _lock:
        if _browsers:
            return
        _playwright = await async_playwright().start()
        _browsers = [
            await _playwright.chromium.launch(headless=True, args=_LAUNCH_ARGS)
            for _ in range(BROWSER_POOL_SIZE)
        ]


async def _pick_browser() -> Browser:
    if not _browsers:
        await start()
    for _ in range(len(_browsers)):
        browser = _browsers[next(_counter) % len(_browsers)]
        if browser.is_connected():
            return browser
    # Barcha brauzerlar kutilmaganda uzilib qolgan bo'lsa, pulni (Playwright
    # drayveri bilan birga) to'liq yopib, qayta ko'taramiz — aks holda eski
    # drayver jarayoni oqib qolardi.
    async with _lock:
        await _shutdown_unlocked()
    await start()
    return _browsers[0]


async def new_context(storage_state: dict | None = None) -> BrowserContext:
    """Puldagi brauzerlardan birida yangi, izolyatsiyalangan context ochadi."""
    global _last_used
    browser = await _pick_browser()
    _last_used = time.monotonic()
    return await browser.new_context(storage_state=storage_state, locale="uz-UZ")


async def shutdown() -> None:
    async with _lock:
        await _shutdown_unlocked()


async def _shutdown_unlocked() -> None:
    global _playwright, _browsers
    for browser in _browsers:
        try:
            await browser.close()
        except Exception:
            pass
    _browsers = []
    if _playwright is not None:
        try:
            await _playwright.stop()
        except Exception:
            pass
        _playwright = None


_pinned = 0


def pin() -> None:
    """Ochiq login jarayoni bor — brauzer "bo'sh" deb yopilmasin
    (foydalanuvchi SMS/parolni yozayotgan bo'lishi mumkin)."""
    global _pinned, _last_used
    _pinned += 1
    _last_used = time.monotonic()


def unpin() -> None:
    global _pinned, _last_used
    _pinned = max(0, _pinned - 1)
    _last_used = time.monotonic()


async def close_if_idle() -> None:
    """``IDLE_TIMEOUT_SECONDS`` davomida foydalanilmagan bo'lsa, brauzer
    puli yopiladi — RAM band bo'lmasin uchun (keyingi ehtiyojda qayta
    lazy ko'tariladi, bir necha soniya sarflanadi, xolos)."""
    if _pinned:
        return
    if _browsers and (time.monotonic() - _last_used) > IDLE_TIMEOUT_SECONDS:
        await shutdown()
