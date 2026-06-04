# Alice Assistant - Yandex Alice Enterprise Skill

Приватный навык для Яндекс.Алисы, построенный на FastAPI с интеграцией GigaChat и Telegram.

## Функциональность

- 📝 **Логирование заметок** через голосовые команды Яндекс.Алисы
- 🤖 **Структурированная агрегация** протоколов с помощью GigaChat AI
- 📱 **Отправка уведомлений** в Telegram с красиво оформленными протоколами
- 🔒 **Безопасность** - доступ ограничен конкретным пользователем (Эльдар Ильдусович)
- ✅ **Production-grade тесты** с полным покрытием

## Установка

### 1. Подготовка окружения

```bash
# Клонируем проект
git clone <project-url>
cd alice-assistant

# Создаем виртуальное окружение
python -m venv venv

# Активируем окружение
# На Windows:
venv\Scripts\activate
# На macOS/Linux:
source venv/bin/activate
```

### 2. Установка зависимостей

```bash
pip install -r requirements.txt
```

### 3. Конфигурация

Создаем файл `.env` на основе `.env.example`:

```bash
cp .env.example .env
```

Заполняем следующие переменные в `.env`:

- `GIGACHAT_CREDENTIALS` - Base64 encoded credentials для GigaChat API
- `GIGACHAT_ID` - ID Space в GigaChat
- `ALLOWED_USER_ID` - ID пользователя Эльдара в Яндекс.Алисе
- `TELEGRAM_BOT_TOKEN` - Token Telegram бота (получить через @BotFather)
- `TELEGRAM_CHAT_ID` - ID чата Эльдара в Telegram для отправки протоколов

## Запуск приложения

### Локально для разработки

```bash
uvicorn main:app --reload
```

Приложение будет доступно по адресу `http://localhost:8000`

### Документация API

После запуска приложения, документация доступна по адресам:
- Swagger UI: `http://localhost:8000/docs`
- ReDoc: `http://localhost:8000/redoc`

## Тестирование

### Запуск всех тестов

```bash
pytest
```

### Запуск тестов с покрытием

```bash
pytest --cov=. --cov-report=html
```

Отчет покрытия будет сгенерирован в папке `htmlcov/`

### Запуск конкретного теста

```bash
pytest tests/test_webhook.py::TestAliceWebhookBasic::test_successful_note_save -v
```

### Запуск тестов для конкретного класса

```bash
pytest tests/test_webhook.py::TestAliceWebhookSecurity -v
```

## Архитектура

```
alice-assistant/
├── config.py              # Конфигурация приложения
├── database.py            # Инициализация БД (SQLAlchemy)
├── main.py                # FastAPI приложение и маршруты
├── models/
│   └── note.py            # ORM модель заметки
├── repositories/
│   └── note_repo.py       # Слой доступа к данным
├── schemas/
│   ├── alice.py           # Pydantic схемы для Яндекс.Алисы
│   └── protocol.py        # Схемы протоколов
├── clients/
│   ├── gigachat.py        # Клиент GigaChat API
│   └── telegram.py        # Асинхронный Telegram клиент (httpx)
├── services/
│   ├── assistant.py       # Основной ассистент
│   └── aggregator.py      # Сервис агрегации протоколов
└── tests/
    ├── conftest.py        # Pytest фикстуры и конфигурация
    └── test_webhook.py    # Интеграционные тесты
```

## API Эндпоинты

### POST /webhook/alice

Основной вебхук для получения команд от Яндекс.Алисы.

**Request:**
```json
{
  "meta": {
    "locale": "ru-RU",
    "timezone": "Europe/Moscow",
    "client_id": "client_id"
  },
  "request": {
    "command": "Добавь задачу",
    "nlu": {}
  },
  "session": {
    "session_id": "session_id",
    "user_id": "eldars_user_id",
    "skill_id": "skill_id",
    "new": false
  }
}
```

**Response:**
```json
{
  "response": {
    "text": "Записал.",
    "buttons": [],
    "end_session": false
  },
  "session": {},
  "version": "1.0"
}
```

## Специальные команды

Для триггера агрегации протокола используйте одну из команд:
- "Сформируй протокол"
- "Итоги дня"
- "Собери задачи"
- "Сформировать протокол"

## Тесты - Краткое описание

### TestAliceWebhookBasic
- ✅ Успешное сохранение заметки и проверка ответа Алисы
- ✅ Открытие навыка без команды (приветствие)

### TestAliceWebhookSecurity
- ✅ Отказ в доступе при попытке несанкционированного пользователя
- ✅ Проверка того, что несанкционированный пользователь не может накопить записей

### TestProtocolAggregation
- ✅ Полный цикл агрегации с замоками GigaChat и Telegram
- ✅ Проверка вызова методов агрегации
- ✅ Обработка ошибок при агрегации
- ✅ Агрегация без заметок

### TestTelegramIntegration
- ✅ Проверка форматирования Markdown-протокола
- ✅ Форматирование с пустыми задачами

### TestDatabasePersistence
- ✅ Несколько заметок одного пользователя
- ✅ Проверка атрибутов сохраненной заметки

## Логирование

Приложение использует встроенный Python модуль `logging` с форматом:
```
%(asctime)s - %(levelname)s - %(message)s
```

Логи записываются в консоль и содержат информацию о:
- Попытках несанкционированного доступа
- Ошибках при сохранении заметок
- Ошибках при агрегации и работе с API

## Безопасность

### Основные механизмы защиты

1. **Проверка пользователя** - только ALLOWED_USER_ID может использовать навык
2. **Асинхронная обработка** - предотвращение блокирования при работе с внешними API
3. **Обработка исключений** - graceful error handling с логированием

## Переменные окружения

| Переменная | Описание | Пример |
|-----------|---------|--------|
| GIGACHAT_CREDENTIALS | Base64 credentials для GigaChat | `YWJjZGVmZzEyMzQ1Ng==` |
| GIGACHAT_ID | ID Space в GigaChat | `7bef0000-d000-0000-0000-000000000000` |
| ALLOWED_USER_ID | ID пользователя Эльдара | `eldars_user_123` |
| TELEGRAM_BOT_TOKEN | Telegram Bot Token | `123456:ABC-DEF1234ghIkl-zyx57W2v1u123ew11` |
| TELEGRAM_CHAT_ID | Telegram Chat ID | `123456789` |
| DATABASE_URL | URL базы данных | `sqlite+aiosqlite:///./assistant.db` |

## Разработка

### Запуск с дебаггингом

```bash
uvicorn main:app --reload --log-level debug
```

### Добавление новых тестов

1. Добавляйте новые тесты в `tests/test_webhook.py`
2. Используйте фикстуры из `conftest.py`
3. Запустите тесты: `pytest tests/test_webhook.py::YourTestClass -v`

## Troubleshooting

### "Доступ ограничен" при каждом запросе
- Проверьте, что в `.env` указан правильный `ALLOWED_USER_ID`
- Убедитесь, что user_id в запросе от Алисы совпадает с настроенным

### Ошибка при подключении к GigaChat
- Проверьте корректность `GIGACHAT_CREDENTIALS` и `GIGACHAT_ID`
- Убедитесь, что есть доступ в интернет
- Проверьте логи для деталей ошибки

### Сообщения не приходят в Telegram
- Проверьте, что `TELEGRAM_BOT_TOKEN` корректен
- Убедитесь, что `TELEGRAM_CHAT_ID` - это число (ID чата, а не имя)
- Запустите бота один раз в Telegram, чтобы инициировать чат
- Проверьте логи приложения

## Production Deployment

Для развертывания на продакшене используйте ASGI сервер, например Gunicorn:

```bash
gunicorn main:app --workers 4 --worker-class uvicorn.workers.UvicornWorker --bind 0.0.0.0:8000
```

## Лицензия

MIT

## Контакты

По вопросам разработки и поддержки: [контактная информация]
