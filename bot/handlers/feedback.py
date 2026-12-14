"""Tugma bosilganda darhol "jonli" javob.

Menyu tugmasi (yoki /start) bosilishi bilan — asosiy handler ishini
kutmasdan — foydalanuvchi xabariga animatsion reaksiya qo'yiladi va tepada
"yozmoqda…" holati ko'rinadi. Bu handler alohida guruhda (-1) turadi va
asosiy handlerlarga umuman ta'sir qilmaydi: ikkala amal ham fon vazifasi
sifatida yuboriladi, xato bo'lsa jim o'tadi.
"""

from __future__ import annotations

from telegram import Update
from telegram.constants import ReactionEmoji
from telegram.ext import CommandHandler, ContextTypes, MessageHandler

from .. import ui
from .. import keyboards as kb

_REACTIONS = {
    kb.BTN_SCHEDULE: ReactionEmoji.EYES,
    kb.BTN_FULL_SCHEDULE: ReactionEmoji.EYES,
    kb.BTN_SUBJECTS: ReactionEmoji.NERD_FACE,
    kb.BTN_NB: ReactionEmoji.SALUTING_FACE,
    kb.BTN_TASKS: ReactionEmoji.WRITING_HAND,
    kb.BTN_NOTIFY: ReactionEmoji.HIGH_VOLTAGE_SIGN,
    kb.BTN_NOTIFY_ON: ReactionEmoji.FIRE,
    kb.BTN_NOTIFY_OFF: ReactionEmoji.SLEEPING_FACE,
    kb.BTN_SETTINGS: ReactionEmoji.MAN_TECHNOLOGIST,
    kb.BTN_INFO: ReactionEmoji.HUGGING_FACE,
    kb.BTN_ADMINS: ReactionEmoji.TROPHY,
    kb.BTN_LOGIN: ReactionEmoji.HANDSHAKE,
    kb.BTN_LOGOUT: ReactionEmoji.CRYING_FACE,
    kb.BTN_PERIOD: ReactionEmoji.EYES,
    kb.BTN_TIME_SETTINGS: ReactionEmoji.HIGH_VOLTAGE_SIGN,
    kb.BTN_CREDENTIALS_NEW: ReactionEmoji.WRITING_HAND,
    kb.BTN_CREDENTIALS_CHANGE: ReactionEmoji.WRITING_HAND,
    kb.BTN_BACK: ReactionEmoji.OK_HAND_SIGN,
    kb.BTN_CANCEL: ReactionEmoji.OK_HAND_SIGN,
}


async def _on_button(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message = update.effective_message
    if message is None or update.effective_chat is None:
        return
    emoji = _REACTIONS.get(message.text or "", ReactionEmoji.OK_HAND_SIGN)
    context.application.create_task(ui.react(message, emoji))
    context.application.create_task(ui.action(context.bot, update.effective_chat.id))


async def _on_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message = update.effective_message
    if message is None:
        return
    context.application.create_task(ui.react(message, ReactionEmoji.HUGGING_FACE, big=True))


button_feedback_handler = MessageHandler(kb.menu_button_filter(), _on_button)
start_feedback_handler = CommandHandler("start", _on_start)
