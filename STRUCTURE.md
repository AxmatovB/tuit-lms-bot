# 🗂 Структура проекта — `STRUCTURE.md`

Краткая карта: зачем нужна каждая папка и файл, какой модуль от чего зависит и куда писать новый код.

> Общее описание, установка и принципы работы — в [README.md](README.md).

---

## 📁 Дерево

```text
LMS/
├── 📄 run_bot.py                  # Точка входа: `python run_bot.py`
├── 📁 bot/                        # Весь код приложения (Python-пакет)
│   ├── bot.py                     # Создание Application, post_init/shutdown, polling
│   ├── config.py                  # .env → настройки (единый источник)
│   ├── access.py                  # Роли: супер-админ / админ / обычный пользователь
│   ├── db.py                      # Слой PostgreSQL (пул asyncpg, схема, миграции)
│   ├── crypto.py                  # Шифрование отдельным ключом для каждого chat_id
│   ├── sync.py                    # Центр синхронизации: LMS + расписание + уведомления
│   ├── jobs.py                    # Фоновые задачи (JobQueue): напоминания, синхронизация, очистка
│   ├── browser_pool.py            # Общий пул Playwright/Chromium (lazy + закрытие при простое)
│   ├── tuit_lms.py                # Вход OneID (QR / пароль / SMS), сбор данных LMS, загрузка файлов
│   ├── tuit_schedule.py           # Расписание по паспорту+ПИНФЛ (HTTP без браузера)
│   ├── schedule_view.py           # Логика расписания (чётная/нечётная неделя) и форматирование
│   ├── keyboards.py               # Все кнопки, клавиатуры и тексты кнопок
│   ├── ui.py                      # Эффекты сообщений, реакции, анимация Loader
│   ├── stickers.py                # Анимированные стикеры для разделов
│   ├── health.py                  # GET /health — мини HTTP-сервер для Docker healthcheck
│   └── 📁 handlers/               # Обработчики Telegram (каждый раздел — отдельный файл)
│       ├── __init__.py            # register(): подключает обработчики в ПРАВИЛЬНОМ ПОРЯДКЕ
│       ├── start.py               # /start, главная страница, нераспознанный текст
│       ├── login.py               # OneID: диалоги логин+пароль (2FA) и телефон+SMS
│       ├── settings.py            # ⚙️ Настройки: ID/ПИНФЛ, вход по QR, семестр, время, выход
│       ├── schedule.py            # 📅 Расписание (админ) и 🗓 Полный график (обычный)
│       ├── subjects.py            # 📚 Предметы → темы → скачивание файлов
│       ├── nb.py                  # 📝 Пропуски — анализ лимита (25%)
│       ├── tasks.py               # 📄 Самостоятельные работы + сдача файла в LMS
│       ├── info.py                # ℹ️ Мои данные — карточка студента, контракт
│       ├── notifications.py       # 🔔 Включение/выключение уведомлений
│       ├── admins.py              # 👑 Админы (только супер-админ)
│       ├── feedback.py            # Мгновенная реакция / «печатает…» при нажатии кнопки
│       └── common.py              # Общие помощники: сессия, ID/ПИНФЛ, fresh_sync
├── 📁 docs/
│   ├── user_guide.md              # Руководство для конечного пользователя
│   └── app_rebuild_spec.md        # Спецификация для переписывания бота как веб/мобильного приложения
├── 📁 assets/
│   └── banner.png                 # Заглавное изображение README (и social preview на GitHub)
├── 📁 data/                       # Рабочие файлы (не попадают в git)
│   └── .gitkeep                   #   debug/ — сюда сохраняются скриншот и HTML, если QR не найден
├── 📁 .github/
│   ├── workflows/ci.yml           # CI: lint/импорт на Python 3.10–3.13 + сборка Docker
│   ├── ISSUE_TEMPLATE/            # Формы issue: bug report, feature request
│   ├── PULL_REQUEST_TEMPLATE.md   # Чек-лист для Pull Request
│   └── dependabot.yml             # Еженедельные обновления pip / Docker / Actions
├── 🐳 Dockerfile                  # python:<ver>-slim + Chromium; build-arg PYTHON_VERSION
├── 🐳 docker-compose.yml          # бот + PostgreSQL 17 (именованные volume)
├── 🐳 .dockerignore               # Что исключается из контекста сборки
├── ⚙️ .env.example                # Пример всех переменных окружения (с комментариями)
├── ⚙️ .gitignore / .gitattributes # Правила git (секреты, кеш, LF-окончания строк)
├── 📦 requirements.txt            # Runtime-зависимости (версии зафиксированы)
├── 📦 requirements-dev.txt        # + ruff (lint)
├── 📦 pyproject.toml              # Метаданные, requires-python, настройки ruff
├── 📘 README.md                   # Основная документация
├── 📘 CONTRIBUTING.md             # Правила участия в разработке
├── 📘 SECURITY.md                 # Политика безопасности
├── 📜 LICENSE                     # Лицензия MIT
└── 📘 STRUCTURE.md                # Этот файл
```

---

## 🧱 Слои

Код разделён на слои — верхний вызывает нижний, но не наоборот:

| Слой | Модули | Задача |
|---|---|---|
| **Представление** (Telegram) | `handlers/*`, `keyboards.py`, `ui.py`, `stickers.py`, `schedule_view.py` | Общение с пользователем: кнопки, тексты, анимация |
| **Бизнес-логика** | `sync.py`, `jobs.py`, `access.py` | Что и когда обновляется, кому какое уведомление, кто что видит |
| **Интеграция / хранение** | `tuit_lms.py`, `tuit_schedule.py`, `browser_pool.py`, `db.py`, `crypto.py` | Связь с ТУИТ, PostgreSQL, шифрование |
| **Инфраструктура** | `config.py`, `bot.py`, `health.py` | Настройки, запуск, мониторинг |

### Граф зависимостей (упрощённо)

```text
run_bot.py → bot.bot
               ├── handlers.register ─┬─ handlers/* ──┬─ sync ──┬─ tuit_lms ── browser_pool
               │                      │               │         ├─ tuit_schedule
               │                      │               │         └─ db ── crypto
               │                      │               ├─ access ── db
               │                      │               └─ keyboards, ui, stickers, schedule_view
               ├── jobs.schedule_jobs ── sync, db, access, browser_pool
               └── health ── db
config.py ← все модули (только чтение)
```

---

## 🧭 Куда писать новый код?

| Задача | Файл |
|---|---|
| Новая кнопка меню | `keyboards.py` (текст + клавиатура) → `handlers/<раздел>.py` → регистрация в `handlers/__init__.py` |
| Новая фоновая задача | `jobs.py` → `schedule_jobs()` |
| Новая таблица / столбец | `db.py` → добавить в список `_MIGRATIONS` с `IF NOT EXISTS` (идемпотентно) |
| Новые данные со страницы ТУИТ | `tuit_lms.py` (`COLLECT_SCRIPT` или отдельная функция) → `sync.py` |
| Новая настройка (.env) | `config.py` + `.env.example` + таблица «Переменные окружения» в README |

> ⚠️ **Порядок обработчиков важен:** в `handlers/__init__.py` сначала идут `ConversationHandler`,
> затем кнопки меню, затем callback'и и в самом конце — fallback для нераспознанного текста.
> Если порядок нарушить, текст внутри диалога «перехватит» другой обработчик.

---

## 🗄 Что создаётся во время работы

| Где | Что | В git |
|---|---|---|
| PostgreSQL (volume `pgdata`) | Все данные пользователей | ❌ |
| `data/debug/` (volume `bot_data`) | Скриншот + HTML, если QR не найден (диагностика) | ❌ |
| `__pycache__/` | Байткод Python | ❌ |
