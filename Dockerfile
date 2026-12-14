# syntax=docker/dockerfile:1.7
# ─────────────────────────────────────────────────────────────────────────────
#  TUIT LMS Telegram bot — Docker image
#
#  Версию Python можно выбрать при сборке (3.10 / 3.11 / 3.12 / 3.13):
#      docker build --build-arg PYTHON_VERSION=3.11 -t tuit-lms-bot .
#  или через docker-compose: PYTHON_VERSION=3.13 docker compose build
# ─────────────────────────────────────────────────────────────────────────────
ARG PYTHON_VERSION=3.12

FROM python:${PYTHON_VERSION}-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    # Chromium ставится в общий каталог, доступный любому пользователю
    PLAYWRIGHT_BROWSERS_PATH=/ms-playwright \
    TZ=Asia/Tashkent

WORKDIR /app

# 1) Python-зависимости (отдельный слой — не переустанавливаются при изменении кода)
COPY requirements.txt .
RUN pip install -r requirements.txt

# 2) Chromium + системные библиотеки (под версию playwright из requirements)
RUN python -m playwright install --with-deps chromium \
    && apt-get install -y --no-install-recommends tzdata \
    && rm -rf /var/lib/apt/lists/*

# 3) Код приложения
COPY bot ./bot
COPY run_bot.py ./

# 4) Непривилегированный пользователь (безопасность)
RUN useradd --create-home --uid 10001 bot \
    && mkdir -p /app/data \
    && chown -R bot:bot /app/data
USER bot

EXPOSE 4013

HEALTHCHECK --interval=30s --timeout=10s --start-period=40s --retries=3 \
    CMD python -c "import os,urllib.request;urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"HEALTH_PORT\",\"4013\")}/health',timeout=5)" || exit 1

CMD ["python", "run_bot.py"]
