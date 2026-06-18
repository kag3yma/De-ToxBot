# DeTox Bot

Готовый MVP/финальный каркас бота для VK, собранный по описанию ВКР: FastAPI webhook, VK API client, rule-based и threshold-based модерация, действия `allow`, `rewrite`, `block`, SQLite-хранилище, логирование ошибок, административные команды и опциональные ML-модули.

## Структура проекта

```text
app/
  main.py                 FastAPI-приложение и маршруты
  config.py               настройки из .env
  database.py             SQLite: messages, users, chats, moderation_decisions, errors
  vk_client.py            messages.send, messages.delete, getByConversationMessageId, removeChatUser
  moderation_service.py   rule-based и threshold-based проверка
  rewrite_service.py      rewrite и fallback-логика
  pipeline.py             полный путь события VK от webhook до действия
  commands.py             /members, /kick, /stats
data/
  banned_words.txt        словарь запрещённых слов
scripts/
  init_db.py              создание таблиц
  export_dataset.py       выгрузка решений для дальнейшей разметки
tests/
  pytest-тесты MVP
```

## Быстрый запуск

```bash
python -m venv .venv
.venv\Scripts\activate  # Windows
# source .venv/bin/activate  # Linux/macOS
pip install -r requirements.txt
copy .env.example .env  # Windows
# cp .env.example .env  # Linux/macOS
python scripts/init_db.py
uvicorn app.main:app --reload
```

Проверка:

```bash
curl http://127.0.0.1:8000/health
```

Локальная проверка модерации без VK:

```bash
curl -X POST http://127.0.0.1:8000/moderate/test ^
  -H "Content-Type: application/json" ^
  -d "{\"text\":\"ты дурак!!\"}"
```

## Настройка VK

В `.env` нужно заполнить:

```env
VK_CONFIRMATION_CODE=код_подтверждения_из_VK
VK_GROUP_TOKEN=токен_сообщества
VK_GROUP_ID=id_сообщества
ALLOWED_USER_IDS=id_администратора_1,id_администратора_2
```

В настройках Callback API сообщества VK указывается публичный URL:

```text
https://ваш-домен/vk/callback
```

Для локального теста можно использовать ngrok или другой туннель:

```bash
uvicorn app.main:app --reload
ngrok http 8000
```

В событиях сообщества нужно включить `message_new`.

## Логика действий

- `allow` — сообщение сохраняется в БД, вмешательство не выполняется.
- `rewrite` — исходное сообщение удаляется, бот отправляет нейтральную версию.
- `block` — исходное сообщение удаляется, при `SEND_WARNINGS=true` бот отправляет предупреждение.

Сначала применяется словарь `data/banned_words.txt`, затем threshold-логика. Пороги задаются в `.env`:

```env
TOXICITY_THRESHOLD=0.55
REWRITE_THRESHOLD=0.55
BLOCK_THRESHOLD=0.85
```

## Административные команды

Команды работают только для пользователей из `ALLOWED_USER_IDS` или с ролью `admin` в таблице `users`.

```text
/members          показать участников беседы
/kick <user_id>   удалить пользователя из беседы
/stats            показать статистику сообщений, решений и ошибок
```

## База данных

SQLite создаётся автоматически при старте или командой:

```bash
python scripts/init_db.py
```

Основные таблицы:

- `messages` — входящие сообщения;
- `moderation_decisions` — решения модерации;
- `users` — пользователи и количество предупреждений;
- `chats` — подключённые беседы;
- `errors` — ошибки VK API и внутренние ошибки;
- `processed_events` — защита от повторной обработки одного события.

## ML-режим

По умолчанию ML отключён, чтобы проект запускался без скачивания тяжёлых моделей. Для включения:

```bash
pip install -r requirements-ml.txt
```

И в `.env`:

```env
ML_CLASSIFIER_ENABLED=true
ML_CLASSIFIER_MODEL=cointegrated/rubert-tiny-toxicity
ML_REWRITE_ENABLED=true
ML_REWRITE_MODEL=s-nlp/ruT5-base-detox
```

Если модель не загрузится, проект не падает: сработает fallback на правила и эвристику.

## Тесты

```bash
pytest
```

## Выгрузка данных для будущего обучения

```bash
python scripts/export_dataset.py dataset_export.csv
```

Файл содержит исходный текст, действие, score, причину и rewritten_text. Перед использованием реальных сообщений для обучения их нужно обезличить и проверить вручную.
