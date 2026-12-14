"""Ko'rinish va animatsiya yordamchilari — hamma bo'lim shu yerdan foydalanadi.

Telegram botda "animatsiya" quyidagilar orqali beriladi:

* **Xabar effekti** (``message_effect_id``) — xabar kelganda butun ekranda
  o'ynaydigan animatsiya (🎉 🔥 👍 ❤️ 👎). Faqat shaxsiy chatda ishlaydi;
  Telegram rad etsa, xabar effektsiz qayta yuboriladi (hech narsa yo'qolmaydi).
* **Reaksiya** — foydalanuvchi bosgan tugma xabariga animatsion emoji.
* **Chat action** — tepada "yozmoqda…" / "fayl yubormoqda…" holati.
* **Loader** — jonli (har ~1.6 s da yangilanadigan) yuklanish xabari.
"""

from __future__ import annotations

import asyncio
import html
import logging
import re
from datetime import datetime

from telegram import Bot, Message
from telegram.constants import ChatAction
from telegram.error import BadRequest, RetryAfter, TelegramError

from .config import TIMEZONE

logger = logging.getLogger(__name__)

# Telegram'ning standart (bepul) xabar effektlari.
EFFECTS = {
    "fire": "5104841245755180586",     # 🔥
    "like": "5107584321108051014",     # 👍
    "dislike": "5104858069142078462",  # 👎
    "heart": "5159385139981059251",    # ❤️
    "party": "5046509860389126442",    # 🎉
}

DIVIDER = "━━━━━━━━━━━━━━━━━━━━"


# ------------------------------------------------------------------ matn

def esc(text) -> str:
    return html.escape(str(text or ""), quote=False)


def bar(value: float, total: float, width: int = 10) -> str:
    """Progress chizig'i: ▰▰▰▰▱▱▱▱▱▱"""
    if total <= 0:
        return "▱" * width
    ratio = max(0.0, min(1.0, value / total))
    filled = round(ratio * width)
    if value > 0 and filled == 0:
        filled = 1
    return "▰" * filled + "▱" * (width - filled)


def quote(lines, expandable: bool = False) -> str:
    """Qatorlarni "kartochka" (blockquote) ichiga oladi."""
    body = lines if isinstance(lines, str) else "\n".join(lines)
    tag = "<blockquote expandable>" if expandable else "<blockquote>"
    return f"{tag}{body}</blockquote>"


def visible_len(text: str) -> int:
    """HTML teglarsiz uzunlik (Telegram caption limiti shu bo'yicha hisoblanadi)."""
    return len(html.unescape(re.sub(r"<[^>]+>", "", text)))


def greeting(now: datetime | None = None) -> str:
    hour = (now or datetime.now(TIMEZONE)).hour
    if 5 <= hour < 11:
        return "Xayrli tong"
    if 11 <= hour < 17:
        return "Xayrli kun"
    if 17 <= hour < 23:
        return "Xayrli kech"
    return "Assalomu alaykum"


# ------------------------------------------------------------------ yuborish

async def send(bot: Bot, chat_id: int, text: str, *, effect: str | None = None, **kwargs) -> Message:
    """``send_message`` + ixtiyoriy animatsion effekt (rad etilsa — effektsiz)."""
    kwargs.setdefault("parse_mode", "HTML")
    effect_id = EFFECTS.get(effect or "")
    if effect_id:
        try:
            return await bot.send_message(chat_id, text, message_effect_id=effect_id, **kwargs)
        except BadRequest as exc:
            logger.info("Message effect %s rejected (%s) — sending without it", effect, exc)
    return await bot.send_message(chat_id, text, **kwargs)


async def reply(message: Message, text: str, *, effect: str | None = None, **kwargs) -> Message:
    return await send(message.get_bot(), message.chat_id, text, effect=effect, **kwargs)


async def react(message: Message | None, emoji: str, big: bool = False) -> None:
    """Foydalanuvchi xabariga animatsion reaksiya (xato bo'lsa jim o'tadi)."""
    if message is None:
        return
    try:
        await message.set_reaction(emoji, is_big=big)
    except TelegramError:
        logger.debug("Reaction failed", exc_info=True)


async def action(bot: Bot, chat_id: int, kind: str = ChatAction.TYPING) -> None:
    try:
        await bot.send_chat_action(chat_id, kind)
    except TelegramError:
        logger.debug("Chat action failed", exc_info=True)


# ------------------------------------------------------------------ loader

class Loader:
    """Jonli yuklanish xabari.

        loader = await ui.Loader(bot, chat_id, "LMS'dan yangilanmoqda").start()
        ...uzoq ish...
        await loader.done("✅ Tayyor")     # shu xabarni natijaga almashtiradi
        # yoki: await loader.close()       # xabarni o'chiradi

    Animatsiya fon vazifasida ishlaydi va ``done``/``close`` chaqirilganda
    avval to'liq to'xtaydi — kechikkan kadr yakuniy matnni bosib ketmaydi.
    Telegram flood-limit bersa animatsiya o'zi to'xtaydi (xabar qoladi).
    """

    _WIDTH = 10
    _WINDOW = 3

    def __init__(self, bot: Bot, chat_id: int, title: str, hints: tuple[str, ...] = (),
                 chat_action: str = ChatAction.TYPING, interval: float = 1.6, max_ticks: int = 30):
        self.bot = bot
        self.chat_id = chat_id
        self.title = title
        self.hints = hints
        self.chat_action = chat_action
        self.interval = interval
        self.max_ticks = max_ticks
        self.message: Message | None = None
        self._stop = asyncio.Event()
        self._task: asyncio.Task | None = None

    def _frame(self, i: int) -> str:
        span = self._WIDTH - self._WINDOW + 1
        pos = i % span
        track = "▱" * pos + "▰" * self._WINDOW + "▱" * (self._WIDTH - self._WINDOW - pos)
        icon = "⏳" if i % 2 == 0 else "⌛"
        text = f"{icon} <b>{self.title}</b>\n<code>{track}</code>"
        if self.hints:
            hint = self.hints[min(i // 3, len(self.hints) - 1)]
            text += f"\n<i>{hint}</i>"
        return text

    async def start(self) -> "Loader":
        asyncio.get_running_loop().create_task(action(self.bot, self.chat_id, self.chat_action))
        self.message = await self.bot.send_message(self.chat_id, self._frame(0), parse_mode="HTML")
        self._task = asyncio.get_running_loop().create_task(self._run())
        return self

    async def _run(self) -> None:
        for i in range(1, self.max_ticks + 1):
            try:
                await asyncio.wait_for(self._stop.wait(), timeout=self.interval)
                return
            except asyncio.TimeoutError:
                pass
            try:
                await self.message.edit_text(self._frame(i), parse_mode="HTML")
                if i % 3 == 0:
                    await action(self.bot, self.chat_id, self.chat_action)
            except TelegramError:
                return  # flood-limit yoki xabar o'chirilgan — animatsiyani to'xtatamiz

    async def _halt(self) -> None:
        self._stop.set()
        if self._task is not None:
            try:
                await self._task
            except Exception:
                logger.debug("Loader task failed", exc_info=True)
            self._task = None

    async def close(self) -> None:
        """Animatsiyani to'xtatib, xabarni o'chiradi."""
        await self._halt()
        if self.message is not None:
            try:
                await self.message.delete()
            except TelegramError:
                pass

    async def done(self, text: str, **kwargs) -> Message | None:
        """Animatsiyani to'xtatib, xabarni yakuniy matnga almashtiradi."""
        await self._halt()
        kwargs.setdefault("parse_mode", "HTML")
        for attempt in range(2):
            try:
                return await self.message.edit_text(text, **kwargs)
            except RetryAfter as exc:
                if attempt:
                    raise
                await asyncio.sleep(min(float(exc.retry_after) + 0.5, 15))
            except BadRequest as exc:
                if "not modified" in str(exc).lower():
                    return self.message
                # Xabar o'chirilgan bo'lishi mumkin — yangisini yuboramiz.
                return await self.bot.send_message(self.chat_id, text, **kwargs)
        return None
