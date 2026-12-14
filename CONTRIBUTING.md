# Как внести вклад

Спасибо за интерес к проекту! Перед началом прочитайте [README.md](README.md) и [STRUCTURE.md](STRUCTURE.md).

## Подготовка окружения

```bash
git clone https://github.com/<username>/tuit-lms-bot.git
cd tuit-lms-bot
python -m venv .venv
source .venv/bin/activate              # Windows: .venv\Scripts\activate
python -m pip install -r requirements-dev.txt
python -m playwright install chromium
cp .env.example .env                   # заполните значения
docker compose up -d db                # PostgreSQL для разработки
```

## Процесс

1. Создайте ветку от `main`: `git checkout -b feature/короткое-описание`.
2. Внесите изменения. Куда писать код — см. раздел «Куда писать новый код?» в `STRUCTURE.md`.
3. Проверьте перед коммитом:
   ```bash
   ruff check .
   python -m compileall -q bot run_bot.py
   ```
4. Откройте Pull Request и заполните шаблон.

## Правила

- Поддерживаемые версии Python: **3.10–3.13** — не используйте синтаксис новее 3.10.
- Новые настройки добавляйте в `config.py`, `.env.example` и таблицу в README.
- Изменения схемы БД — только идемпотентные миграции (`IF NOT EXISTS`) в `db.py`.
- Никаких секретов, личных данных студентов, дампов БД и скриншотов с персональными данными в коммитах.
- Тексты интерфейса бота — на узбекском языке; документация — на русском.

## Сообщения о проблемах

- Ошибка → шаблон **Bug report**.
- Идея → шаблон **Feature request**.
- Уязвимость → **не** issue, а приватный отчёт (см. [SECURITY.md](SECURITY.md)).
