import pytest
import json
from unittest.mock import AsyncMock, patch, MagicMock
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from config import settings
from repositories.note_repo import NoteRepository


class TestDiagnostics:
    @pytest.mark.asyncio
    async def test_root(self, test_client: AsyncClient):
        response = await test_client.get("/")

        assert response.status_code == 200
        assert response.json()["status"] == "ok"
        assert response.json()["webhook_method"] == "POST"

    @pytest.mark.asyncio
    async def test_favicon(self, test_client: AsyncClient):
        response = await test_client.get("/favicon.ico")

        assert response.status_code == 204

    @pytest.mark.asyncio
    async def test_webhook_get_diagnostic(self, test_client: AsyncClient):
        response = await test_client.get("/webhook/alice")

        assert response.status_code == 200
        assert response.json()["method"] == "POST"


class TestAliceWebhookBasic:
    """Базовые тесты для эндпоинта /webhook/alice"""

    @pytest.mark.asyncio
    async def test_successful_note_save(
        self, test_client: AsyncClient, test_db: AsyncSession, alice_request_payload: dict
    ):
        """
        Тест 1: Успешное сохранение сырой заметки
        - Проверяет ответ от Алисы
        - Проверяет запись в базу данных
        """
        # Переопределяем user_id на разрешенный
        user_id = settings.ALLOWED_USER_ID
        alice_request_payload["session"]["user_id"] = user_id
        alice_request_payload["request"]["command"] = "Купить молоко завтра"
        alice_request_payload["request"]["original_utterance"] = "Купить молоко завтра"

        # Выполняем запрос
        response = await test_client.post("/webhook/alice", json=alice_request_payload)

        # Проверяем ответ
        assert response.status_code == 200
        response_data = response.json()
        assert response_data["response"]["text"] == "Записал."

        # Проверяем запись в БД
        # Нужно flush, чтобы получить ID
        await test_db.flush()
        repo = NoteRepository(test_db)
        notes = await repo.get_notes_for_today(user_id)
        
        assert len(notes) == 1
        assert notes[0].text == "Купить молоко завтра"
        assert notes[0].user_id == user_id

    @pytest.mark.asyncio
    async def test_open_skill_no_command(
        self, test_client: AsyncClient, alice_request_payload: dict
    ):
        """
        Тест: Открытие навыка без команды
        - Проверяет приветственное сообщение
        """
        alice_request_payload["session"]["user_id"] = settings.ALLOWED_USER_ID
        alice_request_payload["request"]["command"] = ""

        response = await test_client.post("/webhook/alice", json=alice_request_payload)

        assert response.status_code == 200
        response_data = response.json()
        assert "Приветствую" in response_data["response"]["text"]
        assert "Ильдар Ильдусович" in response_data["response"]["text"]
        assert "Слушаю ваши заметки" in response_data["response"]["text"]


class TestAliceWebhookSecurity:
    """Тесты безопасности эндпоинта /webhook/alice"""

    @pytest.mark.asyncio
    async def test_unauthorized_user_access_denied(
        self, test_client: AsyncClient, test_db: AsyncSession, alice_request_payload: dict
    ):
        """
        Тест 2: Безопасность - несанкционированный доступ
        - Если user_id отличается от ALLOWED_USER_ID, должна вернуться ошибка доступа
        - В БД не должно быть записей от этого пользователя
        """
        # Используем другой user_id
        alice_request_payload["session"]["user_id"] = "unauthorized_user_id"
        alice_request_payload["request"]["command"] = "Какая-то команда"

        response = await test_client.post("/webhook/alice", json=alice_request_payload)

        assert response.status_code == 200
        response_data = response.json()
        
        # Проверяем сообщение об отказе
        assert response_data["response"]["text"] == "Доступ ограничен. Этот навык является приватным."

        # Проверяем, что в БД ничего не записалось
        repo = NoteRepository(test_db)
        notes = await repo.get_notes_for_today("unauthorized_user_id")
        assert len(notes) == 0

    @pytest.mark.asyncio
    async def test_unauthorized_user_multiple_attempts(
        self, test_client: AsyncClient, test_db: AsyncSession, alice_request_payload: dict
    ):
        """
        Тест: Несанкционированный пользователь не может накопить записей
        """
        unauthorized_id = "hacker_user"
        alice_request_payload["session"]["user_id"] = unauthorized_id

        # Несколько попыток
        for i in range(3):
            alice_request_payload["request"]["command"] = f"Попытка {i + 1}"
            response = await test_client.post("/webhook/alice", json=alice_request_payload)
            assert response.status_code == 200
            assert "Доступ ограничен" in response.json()["response"]["text"]

        # Проверяем, что ничего не записалось
        repo = NoteRepository(test_db)
        notes = await repo.get_notes_for_today(unauthorized_id)
        assert len(notes) == 0


class TestProtocolAggregation:
    """Тесты триггера "Сформируй протокол" с моками"""

    @pytest.mark.asyncio
    async def test_protocol_generation_with_mocks(
        self,
        test_client: AsyncClient,
        test_db: AsyncSession,
        alice_request_payload: dict,
        mock_gigachat_response: dict,
        mock_telegram_response: dict,
    ):
        """
        Тест 3: Триггер "Сформируй протокол" с замоканными GigaChat и Telegram API
        - Сохраняем несколько заметок
        - Вызываем триггер агрегации
        - Проверяем, что методы вызваны корректно
        - Проверяем результат
        """
        allowed_user_id = settings.ALLOWED_USER_ID
        alice_request_payload["session"]["user_id"] = allowed_user_id

        # 1. Сохраняем тестовые заметки
        notes_text = [
            "Встреча с командой в 10:00",
            "Код-ревью PR #123",
            "Написать документацию",
        ]

        for note_text in notes_text:
            alice_request_payload["request"]["command"] = note_text
            response = await test_client.post("/webhook/alice", json=alice_request_payload)
            assert response.status_code == 200
            assert response.json()["response"]["text"] == "Записал."

        # 2. Проверяем, что заметки в БД
        repo = NoteRepository(test_db)
        notes = await repo.get_notes_for_today(allowed_user_id)
        assert len(notes) == 3

        # 3. Замокируем GigaChat и Telegram
        with patch("services.aggregator.GigaChatClient") as mock_gigachat_class, \
             patch("services.aggregator.TelegramClient") as mock_telegram_class:

            # Настраиваем моки
            mock_gigachat = AsyncMock()
            mock_gigachat.generate_structured_protocol = AsyncMock(
                return_value=json.dumps(mock_gigachat_response["choices"][0]["message"]["content"])
            )
            mock_gigachat_class.return_value = mock_gigachat

            mock_telegram = AsyncMock()
            mock_telegram.send_protocol_notification = AsyncMock(return_value=True)
            mock_telegram_class.return_value = mock_telegram

            # 4. Вызываем триггер агрегации
            alice_request_payload["request"]["command"] = "Сформируй протокол"
            response = await test_client.post("/webhook/alice", json=alice_request_payload)

            # 5. Проверяем ответ Алисы
            assert response.status_code == 200
            response_data = response.json()
            assert "Протокол успешно сформирован" in response_data["response"]["text"]

            # 6. Проверяем, что методы были вызваны
            mock_gigachat.generate_structured_protocol.assert_called_once()
            mock_telegram.send_protocol_notification.assert_called_once()

            # Проверяем аргументы вызова Telegram
            call_kwargs = mock_telegram.send_protocol_notification.call_args
            assert call_kwargs[1]["chat_id"] == settings.TELEGRAM_CHAT_ID

    @pytest.mark.asyncio
    async def test_protocol_generation_empty_notes(
        self,
        test_client: AsyncClient,
        alice_request_payload: dict,
        mock_telegram_response: dict,
    ):
        """
        Тест: Агрегация без заметок
        - Если за день нет заметок, протокол должен быть пустым
        """
        allowed_user_id = settings.ALLOWED_USER_ID
        alice_request_payload["session"]["user_id"] = allowed_user_id

        with patch("services.aggregator.GigaChatClient") as mock_gigachat_class, \
             patch("services.aggregator.TelegramClient") as mock_telegram_class:

            empty_protocol = '{"tasks": [], "ideas": [], "status": "Заметок за сегодня нет"}'

            mock_gigachat = AsyncMock()
            mock_gigachat.generate_structured_protocol = AsyncMock(return_value=empty_protocol)
            mock_gigachat_class.return_value = mock_gigachat

            mock_telegram = AsyncMock()
            mock_telegram.send_protocol_notification = AsyncMock(return_value=True)
            mock_telegram_class.return_value = mock_telegram

            # Триггер без предварительных заметок
            alice_request_payload["request"]["command"] = "Сформируй протокол"
            response = await test_client.post("/webhook/alice", json=alice_request_payload)

            assert response.status_code == 200
            # generate_structured_protocol должна быть вызвана, но для пустого списка

    @pytest.mark.asyncio
    async def test_protocol_aggregation_error_handling(
        self,
        test_client: AsyncClient,
        test_db: AsyncSession,
        alice_request_payload: dict,
    ):
        """
        Тест: Обработка ошибок при агрегации
        - Если GigaChat вернет ошибку, приложение не должно упасть
        - Пользователь получит сообщение об ошибке
        """
        allowed_user_id = settings.ALLOWED_USER_ID
        alice_request_payload["session"]["user_id"] = allowed_user_id

        # Сохраняем заметку
        alice_request_payload["request"]["command"] = "Тестовая заметка"
        response = await test_client.post("/webhook/alice", json=alice_request_payload)
        assert response.status_code == 200

        # Замокируем GigaChat с ошибкой
        with patch("services.aggregator.GigaChatClient") as mock_gigachat_class:
            mock_gigachat = AsyncMock()
            mock_gigachat.generate_structured_protocol = AsyncMock(
                side_effect=Exception("GigaChat API ошибка")
            )
            mock_gigachat_class.return_value = mock_gigachat

            # Вызываем триггер
            alice_request_payload["request"]["command"] = "Сформируй протокол"
            response = await test_client.post("/webhook/alice", json=alice_request_payload)

            # Проверяем обработку ошибки
            assert response.status_code == 200
            response_data = response.json()
            assert "Не удалось собрать протокол" in response_data["response"]["text"]


class TestTelegramIntegration:
    """Тесты интеграции с Telegram клиентом"""

    @pytest.mark.asyncio
    async def test_telegram_protocol_formatting(self):
        """
        Тест: Проверка форматирования протокола в Markdown
        """
        from clients.telegram import TelegramClient

        client = TelegramClient()

        protocol_data = {
            "tasks": [
                {
                    "title": "Встреча с командой",
                    "context": "Обсудить новый проект",
                    "assignee": "Эльдар Ильдусович"
                }
            ],
            "ideas": ["Внедрить CI/CD", "Оптимизировать запросы"],
            "status": "День продуктивный"
        }

        formatted = client._format_protocol_to_markdown(protocol_data)

        # Проверяем наличие ключевых элементов
        assert "📋 *Итоги дня и задачи*" in formatted
        assert "📌 Задачи:" in formatted
        assert "👤 Исполнитель:" in formatted
        assert "📝 Контекст:" in formatted
        assert "💡 Идеи и инсайты:" in formatted
        assert "Встреча с командой" in formatted
        assert "Эльдар Ильдусович" in formatted
        assert "День продуктивный" in formatted

    @pytest.mark.asyncio
    async def test_telegram_protocol_with_empty_tasks(self):
        """
        Тест: Форматирование протокола без задач
        """
        from clients.telegram import TelegramClient

        client = TelegramClient()

        protocol_data = {
            "tasks": [],
            "ideas": ["Идея 1"],
            "status": "Нет задач"
        }

        formatted = client._format_protocol_to_markdown(protocol_data)

        # Задачи не должны быть в выводе
        assert "📌 Задачи:" not in formatted
        assert "💡 Идеи и инсайты:" in formatted
        assert "Идея 1" in formatted


class TestDatabasePersistence:
    """Тесты сохранения данных в БД"""

    @pytest.mark.asyncio
    async def test_multiple_notes_same_user(
        self, test_client: AsyncClient, test_db: AsyncSession, alice_request_payload: dict
    ):
        """
        Тест: Несколько заметок одного пользователя
        """
        allowed_user_id = settings.ALLOWED_USER_ID
        alice_request_payload["session"]["user_id"] = allowed_user_id

        notes_text = ["Задача 1", "Задача 2", "Задача 3"]

        for note_text in notes_text:
            alice_request_payload["request"]["command"] = note_text
            response = await test_client.post("/webhook/alice", json=alice_request_payload)
            assert response.status_code == 200

        # Проверяем все заметки в БД
        repo = NoteRepository(test_db)
        notes = await repo.get_notes_for_today(allowed_user_id)

        assert len(notes) == 3
        texts = [note.text for note in notes]
        assert set(texts) == set(notes_text)

    @pytest.mark.asyncio
    async def test_note_attributes(
        self, test_client: AsyncClient, test_db: AsyncSession, alice_request_payload: dict
    ):
        """
        Тест: Проверка атрибутов сохраненной заметки
        """
        allowed_user_id = settings.ALLOWED_USER_ID
        alice_request_payload["session"]["user_id"] = allowed_user_id
        alice_request_payload["request"]["command"] = "Тестовая заметка"

        response = await test_client.post("/webhook/alice", json=alice_request_payload)
        assert response.status_code == 200

        repo = NoteRepository(test_db)
        notes = await repo.get_notes_for_today(allowed_user_id)

        assert len(notes) == 1
        note = notes[0]

        assert note.text == "Тестовая заметка"
        assert note.user_id == allowed_user_id
        assert note.created_at is not None
        assert note.id is not None
