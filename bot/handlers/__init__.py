"""Barcha handlerlarni Application'ga ro'yxatdan o'tkazish.

Tartib muhim: avval suhbatlar (ConversationHandler) — ular o'z holatidagi
matnni "ushlab" olishi kerak; keyin menyu tugmalari va callbacklar; eng
oxirida tanilmagan matn uchun fallback.
"""

from __future__ import annotations

from telegram.ext import Application, CallbackQueryHandler, CommandHandler, MessageHandler, filters

from ..keyboards import (
    BTN_BACK,
    BTN_LOGOUT,
    BTN_PERIOD,
    BTN_SETTINGS,
    BTN_TIME_SETTINGS,
    exact_filter,
)
from . import admins, feedback, info, login, nb, notifications, schedule, settings, start, subjects, tasks


def register(app: Application) -> None:
    # 0) Tugma bosilganda darhol animatsion javob (alohida guruh — asosiy
    #    handlerlarga ta'sir qilmaydi).
    app.add_handler(feedback.button_feedback_handler, group=-1)
    app.add_handler(feedback.start_feedback_handler, group=-1)

    # 1) Suhbatlar
    app.add_handler(login.oneid_conversation)
    app.add_handler(settings.credentials_conversation)
    app.add_handler(admins.add_admin_conversation)

    # 2) Buyruqlar
    app.add_handler(CommandHandler("start", start.start))
    app.add_handler(tasks.task_cancel_handler)

    # 3) Menyu tugmalari (reply keyboard)
    for h in (
        schedule.schedule_menu_handler,
        schedule.full_schedule_handler,
        subjects.subjects_menu_handler,
        nb.nb_menu_handler,
        tasks.tasks_menu_handler,
        notifications.notifications_menu_handler,
        notifications.public_off_handler,
        notifications.public_on_handler,
        admins.admins_menu_handler,
        info.info_menu_handler,
        login.login_menu_handler,
        MessageHandler(exact_filter(BTN_SETTINGS), settings.open_settings),
        MessageHandler(exact_filter(BTN_BACK), settings.back_to_main),
        MessageHandler(exact_filter(BTN_LOGOUT), settings.logout),
        MessageHandler(exact_filter(BTN_PERIOD), settings.open_period),
        MessageHandler(exact_filter(BTN_TIME_SETTINGS), settings.open_time_settings),
    ):
        app.add_handler(h)

    # 4) Inline callbacklar
    for h in (
        login.login_start_callback,
        CallbackQueryHandler(settings.start_login, pattern="^login:qr$"),
        CallbackQueryHandler(settings.cancel_login_callback, pattern="^login:cancel$"),
        CallbackQueryHandler(settings.period_callback, pattern="^period:"),
        CallbackQueryHandler(settings.time_settings_callback, pattern="^time:"),
        schedule.schedule_callback_handler,
        schedule.week_callback_handler,
        subjects.subject_callback_handler,
        subjects.topic_callback_handler,
        subjects.resource_callback_handler,
        nb.nb_subject_handler,
        nb.nb_back_handler,
        tasks.task_callback_handler,
        tasks.task_upload_select_handler,
        tasks.task_upload_do_handler,
        notifications.notifications_callback_handler,
        admins.admins_callback_handler,
    ):
        app.add_handler(h)

    # 5) Hujjat (fayl) yuklash
    app.add_handler(tasks.task_file_handler)

    # 6) Tanilmagan matn
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, start.fallback_text))
