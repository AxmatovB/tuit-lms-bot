"""Iliq animatsion stikerlar — UtyaDuck (o'rdak) stikerlari.

Har bir asosiy bo'lim va harakatga mos animatsion o'rdak stikeri yuboriladi:
- hello: salomlashish (qo'l silkitayotgan o'rdak)
- schedule: dars jadvali (hisob-kitob qilayotgan o'rdak)
- subjects: fanlarim (o'ylanib o'qiyotgan o'rdak)
- nb: NB larim (hayron/havotirli o'rdak)
- tasks: mustaqil ishlar (xat/vazifa ushlagan o'rdak)
- info: ma'lumotlarim / kontrakt (boy/ko'zoynakli o'rdak)
- settings: sozlamalar (qalqonli o'rdak)
- success: muvaffaqiyat / yuklandi (bayram qilayotgan o'rdak)
- done: tasdiq / tayyor (bosh barmog'ini ko'rsatgan o'rdak)
- cancel: bekor qilish (yelkasini qisgan o'rdak)
- morning: xayrli tong
"""

from __future__ import annotations

import logging
import random

from telegram import Bot

from .config import STICKER_SET

logger = logging.getLogger(__name__)

# To'g'ridan-to'g'ri UtyaDuck animatsion stikerlari (tez va 100% aniq)
DIRECT_UTYA_STICKERS: dict[str, list[str]] = {
    "hello": [
        "CAACAgIAAxkDAAILX2rx27rSlIPQ29pEptMJ6nxwYkpxAAIBAQACVp29CiK-nw64wuY0PQQ",  # 👋
        "CAACAgIAAxUAAWrx3NSoAiFL8FklfLgNbn2vi2gXAAINAQACVp29Ckb9Qx0FRNeXPQQ",      # 🤗
    ],
    "schedule": [
        "CAACAgIAAxUAAWrx3NQC_ODxizWgWn3wRGmm8smOAAJLAgACVp29CmJQRdBQ-nGcPQQ",      # 🧮
        "CAACAgIAAxUAAWrx3NQxzHZCGjNlPizj6qTSu34uAAL3AANWnb0KC3IkHUj0DTA9BA",      # 😎
    ],
    "subjects": [
        "CAACAgIAAxUAAWrx3NToSCIa4Sz52hG24CQItlgqAAICAQACVp29Ck7ibIHLQOT_PQQ",      # 🤔
        "CAACAgIAAxUAAWrx3NQC_ODxizWgWn3wRGmm8smOAAJLAgACVp29CmJQRdBQ-nGcPQQ",      # 🧮
    ],
    "nb": [
        "CAACAgIAAxUAAWrx3NTRrEQs_8dkJk8BPrun0CBOAAL0AANWnb0KEViw9dn9VUk9BA",      # 😳
        "CAACAgIAAxUAAWrx3NR7Xf8uxReOFvPGsfWGl870AAL_AANWnb0K2q36feS8QCQ9BA",      # 😱
        "CAACAgIAAxUAAWrx3NTLYuX6H9hrXZbJp-V_oiUXAAJDGAACtsgpSHVLq0W9LDVYPQQ",      # 😢
    ],
    "tasks": [
        "CAACAgIAAxUAAWrx3NRX4vprfalqkY1nU3-wvgABwQACSAIAAladvQoc9XL43CkU0D0E",      # 📨
        "CAACAgIAAxUAAWrx3NRpBHo7Ztpnu5p8zzXWAcWdAAKvJQACm6JwS7g5xX27XghmPQQ",      # 💪
        "CAACAgIAAxUAAWrx3NSBW5_fM0yX8LI3yJr1PXNsAAIFAQACVp29Crfk_bYORV93PQQ",      # 🔥
    ],
    "info": [
        "CAACAgIAAxUAAWrx3NQkAQNhDrEzeaiB1bWckYBsAAIDAQACVp29CgLl0XiH5fpPPQQ",      # 🤑
        "CAACAgIAAxUAAWrx3NQxzHZCGjNlPizj6qTSu34uAAL3AANWnb0KC3IkHUj0DTA9BA",      # 😎
        "CAACAgIAAxUAAWrx3NTaSJgEIFc9uEAvol57yS9OAAIIAQACVp29CgEbgpjRakthPQQ",      # 👌
    ],
    "settings": [
        "CAACAgIAAxUAAWrx3NRbTYvaIim9xiwECv2B0wuQAAJNAgACVp29Cgul1e8_sZd_PQQ",      # 🛡
        "CAACAgIAAxUAAWrx3NR-5nDF8WWUnxAyxcfEEeykAAJOAgACVp29CjD-a22BMgNvPQQ",      # 🤖
    ],
    "success": [
        "CAACAgIAAxUAAWrx3NRX8zi18q2Z99uf1zLDg3-OAAJKAgACVp29CslqxmhgGHrwPQQ",      # 🥳
        "CAACAgIAAxUAAWrx3NQBVWDM9dJ9XqFC0XcXj3xYAAL-AANWnb0K2gRhMC751_89BA",      # 👍
        "CAACAgIAAxUAAWrx3NTaSJgEIFc9uEAvol57yS9OAAIIAQACVp29CgEbgpjRakthPQQ",      # 👌
    ],
    "cancel": [
        "CAACAgIAAxUAAWrx3NQTlJ2U0ys2sPQ-wmhE-SxrAAL5AANWnb0KlWVuqyorGzY9BA",      # 🤷‍♂️
        "CAACAgIAAxUAAWrx3NS0AAH5s9wFPj1PHZf7Dqgq8wAC-AADVp29CnEc44tDt0HgPQQ",      # 🙄
    ],
    "morning": [
        "CAACAgIAAxkDAAILX2rx27rSlIPQ29pEptMJ6nxwYkpxAAIBAQACVp29CiK-nw64wuY0PQQ",  # 👋
        "CAACAgIAAxUAAWrx3NSoAiFL8FklfLgNbn2vi2gXAAINAQACVp29Ckb9Qx0FRNeXPQQ",      # 🤗
    ],
}

_MOODS = {
    "hello": ["👋", "🤗", "😊"],
    "schedule": ["🧮", "😎"],
    "subjects": ["🤔", "🧮"],
    "nb": ["😳", "😱", "😢", "😭"],
    "tasks": ["📨", "💪", "🔥"],
    "info": ["🤑", "😎", "👌"],
    "settings": ["🛡", "🤖"],
    "success": ["🥳", "👍", "🎉"],
    "cancel": ["🤷‍♂️", "🙄"],
    "morning": ["☀️", "👋", "🤗"],
}

_cache: dict[str, list[tuple[str, str]]] | None = None


async def _load(bot: Bot) -> list[tuple[str, str]]:
    global _cache
    if _cache is not None:
        return _cache.get("stickers", [])
    stickers: list[tuple[str, str]] = []
    for name in [STICKER_SET, "HotCherry"]:
        try:
            sticker_set = await bot.get_sticker_set(name)
            stickers = [(s.emoji or "", s.file_id) for s in sticker_set.stickers]
            if stickers:
                break
        except Exception:
            continue
    _cache = {"stickers": stickers}
    return stickers


async def send(bot: Bot, chat_id: int, mood: str) -> None:
    """Kayfiyatga mos animatsion o'rdak stikerini yuboradi."""
    try:
        # Avval to'g'ridan-to'g'ri keshdan tekshirish (eng tezkor)
        direct_list = DIRECT_UTYA_STICKERS.get(mood)
        if direct_list:
            file_id = random.choice(direct_list)
            await bot.send_sticker(chat_id, sticker=file_id)
            return

        # Dinamik to'plamdan emoji bo'yicha qidirish
        stickers = await _load(bot)
        if not stickers:
            return
        wanted = _MOODS.get(mood, [])
        matching = [fid for emoji, fid in stickers if any(w in emoji for w in wanted)]
        file_id = random.choice(matching) if matching else stickers[0][1]
        await bot.send_sticker(chat_id, sticker=file_id)
    except Exception:
        logger.debug("Sticker send failed", exc_info=True)
