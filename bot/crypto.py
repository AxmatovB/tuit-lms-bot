"""Har bir foydalanuvchi uchun alohida kalit bilan shifrlash.

Kalit chat_id + serverdagi maxfiy APP_SECRET asosida PBKDF2 bilan hosil
qilinadi. Shu tufayli faqat o'sha chat_id orqali (ya'ni o'sha foydalanuvchi
nomidan botga murojaat qilinganda) ma'lumot qayta ochiladi.
"""

from __future__ import annotations

import base64
import hashlib
import json
from typing import Any

from cryptography.fernet import Fernet, InvalidToken

from .config import APP_SECRET

_PBKDF2_ITERATIONS = 390_000


def _key_for(chat_id: int) -> bytes:
    raw = hashlib.pbkdf2_hmac(
        "sha256",
        str(chat_id).encode("utf-8"),
        APP_SECRET.encode("utf-8"),
        _PBKDF2_ITERATIONS,
        dklen=32,
    )
    return base64.urlsafe_b64encode(raw)


def encrypt_for(chat_id: int, plaintext: str) -> bytes:
    return Fernet(_key_for(chat_id)).encrypt(plaintext.encode("utf-8"))


def decrypt_for(chat_id: int, token: bytes | None) -> str | None:
    if not token:
        return None
    try:
        return Fernet(_key_for(chat_id)).decrypt(bytes(token)).decode("utf-8")
    except InvalidToken:
        return None


def encrypt_json_for(chat_id: int, data: Any) -> bytes:
    return encrypt_for(chat_id, json.dumps(data, ensure_ascii=False))


def decrypt_json_for(chat_id: int, token: bytes | None) -> Any | None:
    text = decrypt_for(chat_id, token)
    if text is None:
        return None
    try:
        return json.loads(text)
    except (ValueError, TypeError):
        return None
