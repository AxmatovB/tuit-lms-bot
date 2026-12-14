<div align="center">

<img src="assets/banner.png" alt="TUIT LMS Bot" width="100%">

<p>
  <img src="https://img.shields.io/badge/Python-3.10%20%7C%203.11%20%7C%203.12%20%7C%203.13-7aa2f7?style=flat-square&labelColor=3b3f4a" alt="Python">
  <img src="https://img.shields.io/badge/Telegram-PTB%2022.8-7aa2f7?style=flat-square&labelColor=3b3f4a" alt="python-telegram-bot">
  <img src="https://img.shields.io/badge/PostgreSQL-17-7aa2f7?style=flat-square&labelColor=3b3f4a" alt="PostgreSQL">
  <img src="https://img.shields.io/badge/Playwright-1.63-7aa2f7?style=flat-square&labelColor=3b3f4a" alt="Playwright">
  <img src="https://img.shields.io/badge/Docker-Compose-7aa2f7?style=flat-square&labelColor=3b3f4a" alt="Docker">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-e07a3f?style=flat-square&labelColor=3b3f4a" alt="License: MIT"></a>
</p>

**TUIT LMS Bot** — помощник для студентов ТУИТ по `lms.tuit.uz`: расписание занятий, предметы,
пропуски (NB), самостоятельные работы, оценки и данные по контракту в одном Telegram-чате
с автоматическими уведомлениями.

[📖 О проекте](#about) •
[✨ Возможности](#features) •
[👥 Роли](#roles) •
[⚙️ Как это работает](#how-it-works) •
[🧰 Технологии](#tech) •
[🚀 Быстрый старт](#quick-start) •
[🐍 Python](#python-versions) •
[🔧 Настройки](#configuration) •
[🗄 База данных](#database) •
[🔐 Безопасность](#security) •
[🐙 GitHub](#github) •
[🩺 Проблемы](#troubleshooting) •
[📂 Структура](STRUCTURE.md)

</div>

---

<a id="about"></a>
## 📖 О проекте

**TUIT LMS Bot** — Telegram-бот для студентов Ташкентского университета информационных технологий (ТУИТ).
Он входит в `lms.tuit.uz` от имени студента, собирает нужные данные, отслеживает изменения
и показывает результат в Telegram в удобном и понятном виде.

### Проблема

Чтобы узнать «какие сегодня пары», «появилось ли новое задание», «поставили ли оценку»,
«сколько у меня пропусков и сколько осталось до лимита», нужно каждый раз заходить на сайт,
подтверждать вход через OneID и листать несколько страниц. С телефона это медленно и неудобно.

### Решение

- 🔁 **Автоматическое отслеживание:** бот регулярно проверяет LMS в фоне и **сам сообщает**
  о новом задании, оценке, пропуске или изменении расписания.
- ⚡ **Ответ в одно нажатие:** каждый раздел — отдельная кнопка. Данные выдаются из базы
  мгновенно, а если устарели — обновляются в реальном времени.
- 🧮 **Аналитика:** лимит пропусков (25%), часы до дедлайна, процент сданных заданий,
  кредиты и состояние контракта считаются автоматически.
- 🔒 **Безопасность:** паспорт, ПИНФЛ и cookie сессии шифруются отдельным ключом для
  каждого пользователя.

> Бот: [@lms1805_bot](https://t.me/lms1805_bot) · Руководство пользователя:
> [docs/user_guide.md](docs/user_guide.md)
>
> Интерфейс самого бота — на узбекском языке (для студентов ТУИТ).

---

<a id="features"></a>
## ✨ Возможности

| Раздел | Что делает | Источник данных |
|---|---|---|
| 📅 **Расписание** (`Dars jadvali`) | Сегодня, завтра, эта и следующая неделя. Время, аудитория, преподаватель, лекция или практика. Чётная/нечётная неделя определяется автоматически, при необходимости переключается кнопкой 🔁 | `lms.tuit.uz/schedule` (паспорт + ПИНФЛ, HTTP без браузера) |
| 📚 **Мои предметы** (`Fanlarim`) | Предметы, лекционные и практические группы, преподаватели, кредиты, посещаемость. Предмет → темы → прикреплённые файлы, файл бот присылает в чат | `/student/my-courses`, `/student/calendar/{id}`, `/student/study-plan` |
| 📝 **Мои пропуски** (`NB larim`) | Число пропусков по каждому предмету, лимит (темы × 25%), сколько ещё можно пропустить. 🟢 безопасно, 🟠 последний шанс, 🔴 лимит | `/student/attendance/data` |
| 📄 **Самостоятельные работы** (`Mustaqil ishlar`) | Задания, дедлайн (🔥 меньше 24 часов), оценка, статус (отправлено, оценено, просрочено), прогресс-бар. **Сдача файла прямо в LMS** (до 20 МБ) | `/student/my-courses/show/{id}`, `POST /student/my-courses/upload` |
| ℹ️ **Мои данные** (`Ma'lumotlarim`) | Карточка студента: фото, Ф.И.О, группа, курс, направление, куратор, контракт (оплачено, долг, процент) | `/student/info` |
| 🔔 **Уведомления** (`Xabarnoma`) | Новое задание 🆕, оценка 🎓, принятый файл 📤, новый пропуск ⚠️, изменение расписания 🔄, утреннее расписание ☀️, напоминание перед парой ⏰, пары на завтра 🌙 | Фоновые задачи |
| ⚙️ **Настройки** (`Sozlamalar`) | ID/ПИНФЛ, вход через OneID (QR, логин+пароль+2FA, телефон+SMS), выбор семестра, время уведомлений, выход | — |
| 👑 **Админы** (`Adminlar`) | Супер-админ добавляет или удаляет админов, выбрав контакт (`request_users`) или указав chat ID | таблица `admins` |

**Детали UX:** анимированные эффекты сообщений (🎉 🔥 👍), мгновенная реакция на нажатие кнопки,
живой `Loader` (анимация прогресса), стикеры под каждый раздел, цветные кнопки (Bot API 9.4+).
Сообщения с паролем, кодом, паспортом и ПИНФЛ сразу удаляются из чата.

---

<a id="roles"></a>
## 👥 Роли

| | 👑 Супер-админ | 🛡 Админ | 🙂 Обычный пользователь |
|---|---|---|---|
| Кто | `SUPER_ADMIN_ID` из `.env` | Добавленные супер-админом | Все остальные |
| Меню | Все разделы + 👑 Админы | Все разделы | 🗓 Полный график, 🔔/🔕 Уведомления |
| Источник расписания | Свои ID/ПИНФЛ | Свои ID/ПИНФЛ | Расписание, введённое главным админом |
| Утреннее сообщение | Настраивается (06:00–08:00) | Настраивается | 06:00 |
| Перед парой | 10, 15, 30, 45, 60 минут или выкл. | Настраивается | За 1 час |
| Вечером (пары на завтра) | 20:00 | 20:00 | 20:00 |
| Задания, оценки, пропуски | Каждые 2 минуты + вживую по кнопке | Так же | — |

У нового обычного пользователя уведомления включаются автоматически при первом `/start`.

---

<a id="how-it-works"></a>
## ⚙️ Как это работает

### Архитектура

```mermaid
flowchart LR
    U([👤 Пользователь Telegram]) -- Bot API<br/>long polling --> B

    subgraph B [🤖 Процесс бота · asyncio]
        direction TB
        H[handlers/*<br/>кнопки, диалоги] --> S[sync.py<br/>центр синхронизации]
        J[jobs.py<br/>JobQueue] --> S
        S --> L[tuit_lms.py<br/>OneID + LMS]
        S --> T[tuit_schedule.py<br/>расписание по HTTP]
        L --> P[browser_pool.py<br/>пул Chromium]
        S --> D[db.py<br/>пул asyncpg]
        D --> C[crypto.py<br/>Fernet]
        HC[health.py<br/>GET /health]
    end

    P -- headless Chromium --> LMS[(🌐 lms.tuit.uz)]
    T -- urllib POST --> LMS
    P -. OneID .-> ID[(🔐 id.egov.uz)]
    D --> PG[(🐘 PostgreSQL 17)]
```

### 1. Два способа интеграции с ТУИТ

| | Расписание | Предметы, пропуски, задания, профиль |
|---|---|---|
| Вход | Паспорт + ПИНФЛ | OneID (QR, пароль, SMS) |
| Транспорт | Обычный HTTP (`urllib`): `GET` → CSRF-токен → `POST` | Playwright headless Chromium, `fetch()` изнутри страницы |
| Скорость | ~1 секунда, без браузера | Все предметы **параллельно** в одном `evaluate()` (`Promise.all`) |
| Парсер | JSON `initCalendar([...])` → `<table>` → div-блоки (трёхступенчатый fallback) | `COLLECT_SCRIPT`: столбцы определяются **по тексту заголовка** (узб./рус., латиница/кириллица) |

### 2. Вход через OneID (3 способа)

```mermaid
sequenceDiagram
    autonumber
    participant U as 👤 Студент
    participant B as 🤖 Бот
    participant C as 🌐 Chromium (context)
    participant O as 🔐 OneID

    U->>B: 📷 Вход по QR-коду
    B->>C: lms.tuit.uz/auth/login → OneID → вкладка QR
    C->>O: Страница с QR
    loop каждые 2 секунды
        B->>C: Скриншот QR (сравнение по sha1)
        alt QR сменился (~30 с)
            B-->>U: картинка обновляется, ⏳ снова с 0:30
        else не сменился
            B-->>U: каждые 5 с "⏳ 0:24 … 0:06"
        end
    end
    U->>O: Сканирует и подтверждает в приложении
    C-->>B: URL → /student/… (вход выполнен)
    B->>B: storage_state → Fernet → PostgreSQL
    B-->>U: ✅ Вход выполнен + первая синхронизация
```

- **📷 QR:** OneID держит каждый QR-код действительным **30 секунд**. Счётчик под картинкой
  показывает именно эти 30 секунд и начинается заново при появлении нового QR. Если OneID сам
  не обновил код, бот автоматически нажимает кнопку «обновить». Всё окно входа —
  `QR_SESSION_SECONDS` (5 минут).
- **🔑 Логин + пароль:** если включена 2FA, запрашивается SMS-код. Сообщение с паролем сразу удаляется.
- **📱 Телефон + SMS:** номер можно ввести вручную или поделиться контактом Telegram.
- При входе по паролю и SMS страница OneID **остаётся открытой** между сообщениями
  (`browser_pool.pin()`). При отмене, ошибке или по истечении 5 минут она обязательно закрывается.

### 3. Синхронизация LMS

1. `sync_lms()` берёт отдельный `asyncio.Lock` для каждого чата, поэтому даже если фоновая
   задача и кнопка срабатывают одновременно, уведомления не дублируются.
2. Зашифрованные cookie расшифровываются, `COLLECT_SCRIPT` выполняется в новом `BrowserContext`.
3. Если сессия истекла, сначала пробуется `refresh_session()`. Если не помогло, сессия
   помечается как `invalid`, и пользователю предлагается войти заново.
4. **Обновлённые cookie** сохраняются снова. ТУИТ использует sliding-session, поэтому каждая
   синхронизация держит сессию «живой».
5. Предметы, темы, пропуски и задания записываются в базу. `upsert_tasks` находит различия:
   `new`, `graded`, `submitted`.
6. **При первой синхронизации уведомления не отправляются** (`initial`), иначе все старые
   задания пришли бы как «новые».
7. Ключ задания (`v2:<course>:id<data-id>` или хеш) **не зависит от оценки и файла**, поэтому
   после выставления оценки задание не появляется повторно как «новое».

При нажатии кнопки работает `fresh_sync()`: если данные в базе старше `LMS_FRESH_SECONDS` (30 с),
они обновляются вживую, иначе отдаются из базы мгновенно. Если ТУИТ не отвечает, показываются
последние сохранённые данные с предупреждением.

### 4. Фоновые задачи (`jobs.py`)

| Задача | Интервал | Что делает |
|---|---|---|
| `notify_job` | 60 с | Утреннее расписание, напоминание перед парой, вечерние «пары на завтра». Расписание читается из кеша в памяти, без запросов в сеть |
| `lms_sync_job` | `LMS_SYNC_SECONDS` (120 с) | Синхронизация LMS для админов с активной сессией (ограничено `SYNC_CONCURRENCY`) |
| `schedule_refresh_job` | `SCHEDULE_REFRESH_SECONDS` (20 мин) | Повторная загрузка расписания. При изменении — diff-сообщение **всем** пользователям этого расписания |
| `session_refresh_job` | 30 мин | Проактивное продление срока cookie |
| `_housekeeping` | 6 часов | Очистка записей `sent_notifications` старше 3 дней |
| `_browser_pool_idle_check` | 2 мин | Закрытие пула Chromium, не использовавшегося 5 минут (освобождает RAM) |

Повторные уведомления предотвращаются через `sent_notifications` (уникальный ключ) и столбцы
`last_daily_sent` / `last_evening_sent`. Даже после перезапуска бота одно и то же напоминание
не придёт дважды. Утреннее сообщение после 12:00 не отправляется.

### 5. Пул браузеров (`browser_pool.py`)

Запуск нового **процесса** Chromium на каждое действие при большом числе пользователей положит
сервер. Поэтому открывается `BROWSER_POOL_SIZE` постоянных процессов, а каждый запрос получает
лёгкий, полностью изолированный `BrowserContext` (со своими cookie).

- **Lazy:** пул поднимается при первой реальной потребности. Если никто не входил, Chromium не запускается вовсе.
- **Idle-close:** закрывается после 5 минут простоя. Если открыт вход (pin), не закрывается.
- **Self-healing:** если все браузеры отвалились, пул поднимается заново вместе с драйвером Playwright.

### 6. Логика расписания (`schedule_view.py`)

Расписание ТУИТ приходит в двух видах: **шаблон** (каждая пара один раз, `type`: 1 — каждую
неделю, 2 — нечётная, 3 — чётная) или **с датами** (каждая неделя отдельно). `events_for_date()`
корректно обрабатывает оба: в шаблоне — по дню недели и чётности, с датами — по точной дате,
а вне диапазона проецирует ближайшую неделю. Имена преподавателей подставляются по коду группы
из предметов LMS.

### 7. Health-check

`GET /health` (порт `4013`) выполняет `SELECT 1` в БД и возвращает состояние пула. Если БД
недоступна, возвращается `503 degraded`. Docker `HEALTHCHECK` использует этот endpoint.

```json
{"status": "ok", "service": "tuit-lms-bot", "uptime_seconds": 3600, "db": "ok", "db_pool_size": 2, "db_pool_idle": 2}
```

---

<a id="tech"></a>
## 🧰 Технологии

| Технология | Версия | Зачем |
|---|---|---|
| ![Python](https://img.shields.io/badge/-Python-3776AB?logo=python&logoColor=white) | 3.10 – 3.13 | Полностью асинхронный код (`asyncio`), на Linux — `uvloop` |
| ![PTB](https://img.shields.io/badge/-python--telegram--bot-26A5E4?logo=telegram&logoColor=white) | 22.8 | Bot API, `ConversationHandler`, `JobQueue`, 256 параллельных апдейтов |
| ![Playwright](https://img.shields.io/badge/-Playwright-2EAD33?logo=playwright&logoColor=white) | 1.63 | Вход через OneID и страницы LMS с JavaScript |
| ![PostgreSQL](https://img.shields.io/badge/-PostgreSQL-4169E1?logo=postgresql&logoColor=white) | 17 | Основная база (пул соединений asyncpg) |
| ![Cryptography](https://img.shields.io/badge/-cryptography-555?logo=letsencrypt&logoColor=white) | 50 | Fernet (AES-128-CBC + HMAC) + PBKDF2-SHA256 |
| ![Pillow](https://img.shields.io/badge/-Pillow-3776AB?logo=python&logoColor=white) | 12 | Увеличение QR-кода и белая рамка |
| ![Docker](https://img.shields.io/badge/-Docker-2496ED?logo=docker&logoColor=white) | Compose v2 | Бот и база одной командой |
| ![GitHub Actions](https://img.shields.io/badge/-GitHub_Actions-2088FF?logo=githubactions&logoColor=white) | — | CI: матрица Python 3.10–3.13 + сборка Docker |

---

<a id="quick-start"></a>
## 🚀 Быстрый старт

### Требования

- 🐳 [Docker Desktop](https://www.docker.com/products/docker-desktop/) (или Docker Engine + Compose v2)
- 🤖 Токен бота от [@BotFather](https://t.me/BotFather)
- 🆔 Ваш Telegram chat ID ([@userinfobot](https://t.me/userinfobot))

### 1. Клонирование и настройка

```bash
git clone https://github.com/<username>/tuit-lms-bot.git
cd tuit-lms-bot
cp .env.example .env          # Windows: copy .env.example .env
```

Заполните в `.env` как минимум:

```dotenv
BOT_TOKEN=123456789:AAAA...
APP_SECRET=<python -c "import secrets; print(secrets.token_urlsafe(48))">
SUPER_ADMIN_ID=123456789
POSTGRES_PASSWORD=надёжный-пароль
```

### 2. Запуск

```bash
docker compose up -d --build     # бот + PostgreSQL
docker compose logs -f bot       # логи
curl http://localhost:4013/health
```

### 3. Управление

| Команда | Назначение |
|---|---|
| `docker compose ps` | Статус и healthcheck |
| `docker compose restart bot` | Перезапуск бота |
| `docker compose up -d --build bot` | Обновление после изменения кода |
| `docker compose down` | Остановка (данные сохраняются в volume) |
| `docker compose exec db pg_dump -U postgres tuit_lms_bot > backup.sql` | Резервная копия |
| `docker compose exec -T db psql -U postgres tuit_lms_bot < backup.sql` | Восстановление из копии |

### Без Docker (локальная разработка)

```bash
python -m venv .venv
source .venv/bin/activate              # Windows: .venv\Scripts\activate
python -m pip install -r requirements-dev.txt
python -m playwright install chromium  # Linux: --with-deps chromium
# PostgreSQL должен быть запущен, DATABASE_URL в .env должен на него указывать
python run_bot.py
```

Таблицы создаются **автоматически** при первом запуске (`db.init_db()`).
Миграции идемпотентны (`IF NOT EXISTS`), поэтому повторный запуск безопасен.

---

<a id="python-versions"></a>
## 🐍 Версии Python

| Версия | Статус | Примечание |
|---|---|---|
| 3.10 | ✅ | Минимальная версия |
| 3.11 | ✅ | |
| 3.12 | ✅ | По умолчанию в Docker |
| 3.13 | ✅ | |

Docker-образ можно собрать с любой из версий:

```bash
PYTHON_VERSION=3.11 docker compose up -d --build
# или
docker build --build-arg PYTHON_VERSION=3.13 -t tuit-lms-bot:py3.13 .
```

`uvloop` устанавливается только на Linux и macOS (через platform marker в `requirements.txt`).
На Windows бот автоматически использует стандартный цикл `asyncio`. CI на каждый push проверяет
все четыре версии (`.github/workflows/ci.yml`).

---

<a id="configuration"></a>
## 🔧 Переменные окружения

Полный пример с комментариями: [`.env.example`](.env.example).

| Переменная | Обязательна | По умолчанию | Описание |
|---|:---:|---|---|
| `BOT_TOKEN` | ✅ | — | Токен от @BotFather |
| `APP_SECRET` | ✅ | — | Ключ шифрования. **При смене сохранённые данные станут нечитаемыми** |
| `SUPER_ADMIN_ID` | ✅ | — | Chat ID главного админа |
| `POSTGRES_PASSWORD` | ✅ | — | Пароль PostgreSQL (compose) |
| `DATABASE_URL` | ✅* | — | *При запуске без Docker. В Compose автоматически указывает на сервис `db` |
| `POSTGRES_USER` / `POSTGRES_DB` | | `postgres` / `tuit_lms_bot` | Для Compose |
| `PYTHON_VERSION` | | `3.12` | Версия Python в Docker-образе |
| `HEALTH_PORT` | | `4013` | Порт health-check |
| `DB_POOL_MIN_SIZE` / `DB_POOL_MAX_SIZE` | | `2` / `20` | Размер пула asyncpg |
| `BROWSER_POOL_SIZE` | | `2` | Число постоянных процессов Chromium |
| `SYNC_CONCURRENCY` | | `5` | Параллельных пользователей в фоновой синхронизации LMS |
| `SCHEDULE_CONCURRENCY` | | `10` | Параллельных запросов при обновлении расписания |
| `LMS_SYNC_SECONDS` | | `120` | Интервал фоновой синхронизации LMS для админов |
| `LMS_FRESH_SECONDS` | | `30` | Данные старше этого значения обновляются вживую по кнопке |
| `SCHEDULE_REFRESH_SECONDS` | | `1200` | Интервал проверки изменений расписания |
| `QR_LIFETIME_SECONDS` | | `30` | Срок действия одного QR-кода OneID (счётчик) |
| `QR_SESSION_SECONDS` | | `300` | Общее окно входа по QR |
| `STICKER_SET` | | `UtyaDuck` | Набор стикеров |

> 💡 Значения по умолчанию подходят для **небольшого сервера (1–2 ГБ RAM)**. При росте числа
> пользователей сначала увеличьте `BROWSER_POOL_SIZE` и `SYNC_CONCURRENCY`, затем `DB_POOL_MAX_SIZE`.

---

<a id="database"></a>
## 🗄 База данных

PostgreSQL 17. Все пользовательские таблицы имеют ключ `chat_id`, и каждый запрос фильтруется
по этому столбцу, поэтому данные пользователей не смешиваются.

```mermaid
erDiagram
    users ||--o{ subjects : "chat_id"
    users ||--o{ topics : "chat_id"
    users ||--o{ tasks : "chat_id"
    users ||--o{ nb_items : "chat_id"
    users ||--o{ activity_log : "chat_id"
    users ||--o{ sent_notifications : "chat_id"
    users ||--o| admins : "chat_id"
    users ||--o| schedule_cache : "owner_id"

    users {
        bigint chat_id PK
        bytea passport_enc "Fernet"
        bytea pin_enc "Fernet"
        bytea session_enc "Fernet cookie"
        bool session_valid
        bool notifications_enabled
        int daily_notify_hour
        int before_class_minutes
        text student_info_json
    }
    tasks {
        text task_key PK "ключ v2"
        text grade
        bool submitted
        text payload_json
    }
    schedule_cache {
        bigint owner_id PK
        text events_json
        text fingerprint
    }
```

| Таблица | Содержимое |
|---|---|
| `users` | Профиль, зашифрованные паспорт/ПИНФЛ/сессия, настройки, даты последних отправленных сообщений |
| `subjects`, `topics` | Предметы, темы и прикреплённые файлы (заменяются при каждой синхронизации) |
| `tasks`, `nb_items` | Задания и пропуски. Для обнаружения изменений и отправки уведомлений |
| `schedule_cache` | Кеш расписания по владельцу + fingerprint (обнаружение изменений) |
| `admins` | Дополнительные админы |
| `bot_settings` | Глобальные настройки (например, переключение чётной/нечётной недели) |
| `sent_notifications` | Защита от повторных напоминаний |
| `activity_log` | История действий пользователей |
| `schedule_events` | Расписание в старом формате (сейчас не используется, оставлено для совместимости) |

---

<a id="security"></a>
## 🔐 Безопасность

- **Отдельный ключ для каждого пользователя:** `key = PBKDF2-HMAC-SHA256(chat_id, APP_SECRET, 390 000 итераций)`
  → Fernet. Даже при утечке файла базы без `APP_SECRET` ничего не расшифровать. Ключ одного
  пользователя не открывает данные другого.
- **Секретные сообщения удаляются:** сообщения с паролем, SMS/2FA-кодом, паспортом и ПИНФЛ
  сразу удаляются из чата.
- **Изоляция:** каждый запрос к LMS выполняется в отдельном `BrowserContext` (свои cookie).
- **Секреты не попадают в git:** `.env`, `data/`, дампы и базы перечислены в `.gitignore`.
- **Контейнер:** бот работает от непривилегированного пользователя `bot` (uid 10001).
- **Роли:** декораторы `@admin_only` и `@super_admin_only` защищают каждый обработчик.

> ⚠️ Не теряйте и никому не передавайте `APP_SECRET`. Если он потерян, всем пользователям
> придётся заново ввести ID/ПИНФЛ и снова войти.

---

<a id="github"></a>
## 🐙 Публикация на GitHub

Проект готов к GitHub: `.gitignore` исключает секреты (`.env`) и рабочие файлы, CI-workflow настроен.

```bash
git init
git add .
git status                       # убедитесь, что .env и data/ НЕ в списке!
git commit -m "Initial commit: TUIT LMS Telegram bot"
git branch -M main
git remote add origin https://github.com/<username>/tuit-lms-bot.git
git push -u origin main
```

На GitHub загрузите `assets/banner.png` в **Settings → General → Social preview**.

---

<a id="troubleshooting"></a>
## 🩺 Решение проблем

<details>
<summary><b>😕 «QR kodni sahifadan topa olmadim» (QR-код не найден на странице)</b></summary>

Возможно, изменился дизайн страницы ТУИТ/OneID. Скриншот и HTML сохраняются в `data/debug/`
(в Docker — volume `bot_data`). По этим файлам обновите селекторы в `screenshot_qr()` в `tuit_lms.py`.
</details>

<details>
<summary><b>⚠️ «TUIT sessiyasi muddati (12 soat) tugadi» (сессия ТУИТ истекла)</b></summary>

Сервер ТУИТ держит сессию максимум ~12 часов. Бот продлевает cookie в фоне, но после этого
лимита нужно снова войти через OneID. Сохранённые предметы и задания остаются в базе.
</details>

<details>
<summary><b>💥 Chromium не хватает памяти или «Target closed»</b></summary>

Уменьшите `BROWSER_POOL_SIZE` и `SYNC_CONCURRENCY` либо увеличьте `mem_limit` / `shm_size`
в `docker-compose.yml`.
</details>

<details>
<summary><b>🐘 Бот не запускается: ошибка подключения к БД</b></summary>

Проверьте через `docker compose ps`, что сервис `db` в состоянии `healthy`. Если запускаете без
Docker, проверьте `DATABASE_URL` в `.env` и что PostgreSQL запущен.
</details>

<details>
<summary><b>🔑 «SUPER_ADMIN_ID .env faylida ko'rsatilmagan»</b></summary>

Добавьте в `.env` строку `SUPER_ADMIN_ID=<ваш chat ID>` (узнать можно через @userinfobot).
</details>

---

<a id="limitations"></a>
## 🚧 Известные ограничения

- **Пропуски (NB)** берутся из записей посещаемости (`attendance`). Отдельного endpoint'а для NB в ТУИТ нет.
- **Тип занятия** (лекция/практика) определяется по тексту и CSS-классу. При изменении
  структуры ТУИТ может потребоваться доработка.
- **Селекторы QR** рассчитаны на текущий вид страницы OneID.
- Telegram-бот не может скачать файл больше **20 МБ** (ограничение Bot API).

---

<a id="docs"></a>
## 📚 Документация

| Файл | Для кого |
|---|---|
| [STRUCTURE.md](STRUCTURE.md) | Разработчик: папки, слои, куда писать новый код |
| [docs/user_guide.md](docs/user_guide.md) | Студент: как пользоваться ботом |
| [docs/app_rebuild_spec.md](docs/app_rebuild_spec.md) | Спецификация для переписывания бота как веб/мобильного приложения |
| [CONTRIBUTING.md](CONTRIBUTING.md) | Как внести вклад: окружение, проверки, правила |
| [SECURITY.md](SECURITY.md) | Как сообщить об уязвимости |

<a id="license"></a>
## 📄 Лицензия

Проект распространяется под лицензией **MIT** — см. файл [LICENSE](LICENSE).

<div align="center">

---

[⬆️ Наверх](#about)

</div>
