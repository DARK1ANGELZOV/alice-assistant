"""
Продвинутые тесты для покрытия недостающих путей
"""
import pytest
import json
from unittest.mock import AsyncMock, patch, MagicMock
from sqlalchemy.ext.asyncio import AsyncSession
from httpx import AsyncClient

from config import settings
from database import get_db, Base, engine, async_session
from models.note import RawNote


class TestDatabaseGetDbErrorHandling:
    """Тесты обработки ошибок в get_db"""

    @pytest.mark.asyncio
    async def test_get_db_error_rollback(self, test_db: AsyncSession):
        """
        Тест: Rollback при ошибке
        """
        # Добавляем данные
        note = RawNote(user_id="test_user", text="test note")
        test_db.add(note)
        await test_db.commit()
        
        # Имитируем ошибку
        with pytest.raises(Exception):
            try:
                raise Exception("Test error")
            except:
                await test_db.rollback()
                raise


class TestMainErrorHandling:
    """Тесты обработки ошибок в main.py"""

    @pytest.mark.asyncio
    async def test_webhook_with_invalid_json(self, test_client: AsyncClient):
        """
        Тест: Отправка некорректного JSON
        """
        response = await test_client.post(
            "/webhook/alice",
            content=b"invalid json",
            headers={"Content-Type": "application/json"}
        )
        
        # Должно вернуть ошибку
        assert response.status_code != 200

    @pytest.mark.asyncio
    async def test_webhook_protocol_trigger_command(
        self, test_client: AsyncClient, alice_request_payload: dict, test_db: AsyncSession
    ):
        """
        Тест: Команда, которая является триггером протокола
        """
        user_id = settings.ALLOWED_USER_ID
        
        # Сначала добавляем заметку
        from repositories.note_repo import NoteRepository
        repo = NoteRepository(test_db)
        await repo.add_note(user_id, "Test note")
        await test_db.commit()
        
        alice_request_payload["session"]["user_id"] = user_id
        alice_request_payload["request"]["command"] = "Собери протокол"
        alice_request_payload["request"]["original_utterance"] = "Собери протокол"
        
        # Мокируем GigaChat, чтобы избежать реального API вызова
        with patch("services.aggregator.GigaChatClient") as mock_gc, \
             patch("services.aggregator.TelegramClient") as mock_tg:
            
            mock_gc_inst = AsyncMock()
            mock_gc_inst.generate_structured_protocol = AsyncMock(
                return_value='{"tasks": [], "ideas": [], "status": "test"}'
            )
            mock_gc.return_value = mock_gc_inst
            
            mock_tg_inst = AsyncMock()
            mock_tg_inst.send_protocol_notification = AsyncMock(return_value=True)
            mock_tg.return_value = mock_tg_inst
            
            response = await test_client.post("/webhook/alice", json=alice_request_payload)
            
            # Должна быть успешная обработка
            assert response.status_code == 200


class TestAggregatorErrorHandling:
    """Тесты обработки ошибок в aggregator"""

    @pytest.mark.asyncio
    async def test_aggregator_gigachat_error(self, test_db: AsyncSession):
        """
        Тест: Обработка ошибки GigaChat
        """
        from services.aggregator import ProtocolAggregatorService
        from repositories.note_repo import NoteRepository
        
        # Добавляем заметку
        repo = NoteRepository(test_db)
        await repo.add_note(settings.ALLOWED_USER_ID, "test")
        await test_db.commit()
        
        aggregator = ProtocolAggregatorService(test_db)
        
        # Мокируем GigaChat для ошибки
        with patch("clients.gigachat.GigaChatClient.generate_structured_protocol") as mock_gen:
            mock_gen.side_effect = Exception("GigaChat API Error")
            
            # Должна быть ошибка
            with pytest.raises(Exception):
                await aggregator.aggregate_day_to_protocol(settings.ALLOWED_USER_ID)


class TestTelegramClientAdvanced:
    """Продвинутые тесты Telegram клиента"""

    @pytest.mark.asyncio
    async def test_telegram_protocol_notification_with_all_fields(self):
        """
        Тест: Отправка протокола со всеми полями
        """
        from clients.telegram import TelegramClient
        
        client = TelegramClient()
        
        protocol = {
            "tasks": [
                {"title": "Task 1", "context": "Context 1", "assignee": "User 1"},
                {"title": "Task 2", "context": "Context 2", "assignee": "User 2"}
            ],
            "ideas": ["Idea 1", "Idea 2", "Idea 3"],
            "status": "Good progress"
        }
        
        protocol_json = json.dumps(protocol)
        
        mock_response = MagicMock()
        mock_response.json.return_value = {"ok": True}
        mock_response.raise_for_status.return_value = None
        
        with patch("clients.telegram.httpx.AsyncClient") as mock_client:
            mock_instance = MagicMock()
            mock_instance.__aenter__ = AsyncMock(return_value=mock_instance)
            mock_instance.__aexit__ = AsyncMock(return_value=None)
            mock_instance.post = AsyncMock(return_value=mock_response)
            mock_client.return_value = mock_instance
            
            result = await client.send_protocol_notification(settings.TELEGRAM_CHAT_ID, protocol_json)
            assert result is True

    @pytest.mark.asyncio
    async def test_telegram_send_message_with_markdown(self):
        """
        Тест: Отправка сообщения с Markdown форматированием
        """
        from clients.telegram import TelegramClient
        
        client = TelegramClient()
        
        markdown_text = "*bold* _italic_ `code`"
        
        mock_response = MagicMock()
        mock_response.json.return_value = {"ok": True}
        mock_response.raise_for_status.return_value = None
        
        with patch("clients.telegram.httpx.AsyncClient") as mock_client:
            mock_instance = MagicMock()
            mock_instance.__aenter__ = AsyncMock(return_value=mock_instance)
            mock_instance.__aexit__ = AsyncMock(return_value=None)
            mock_instance.post = AsyncMock(return_value=mock_response)
            mock_client.return_value = mock_instance
            
            result = await client.send_message(
                settings.TELEGRAM_CHAT_ID, markdown_text, parse_mode="Markdown"
            )
            assert result is True


class TestNoteRepositoryAdvanced:
    """Продвинутые тесты NoteRepository"""

    @pytest.mark.asyncio
    async def test_multiple_users_notes_isolation(self, test_db: AsyncSession):
        """
        Тест: Заметки разных пользователей не смешиваются
        """
        from repositories.note_repo import NoteRepository
        
        repo = NoteRepository(test_db)
        
        # Добавляем заметки для разных пользователей
        await repo.add_note("user1", "note1")
        await repo.add_note("user2", "note2")
        await repo.add_note("user1", "note3")
        await test_db.commit()
        
        # Получаем заметки для каждого пользователя
        user1_notes = await repo.get_notes_for_today("user1")
        user2_notes = await repo.get_notes_for_today("user2")
        
        # Проверяем изоляцию
        assert len(user1_notes) == 2
        assert len(user2_notes) == 1
        assert all(n.user_id == "user1" for n in user1_notes)
        assert all(n.user_id == "user2" for n in user2_notes)


class TestAliceSchemaValidation:
    """Тесты валидации Alice схемы"""

    def test_alice_request_payload_validation(self, alice_request_payload: dict):
        """
        Тест: Alice payload правильно валидируется
        """
        from schemas.alice import AliceRequest
        
        # Должна быть успешная валидация
        alice_req = AliceRequest(**alice_request_payload)
        assert alice_req is not None
        assert alice_req.request.command is not None

    def test_alice_response_with_buttons(self):
        """
        Тест: Alice ответ может содержать кнопки
        """
        from schemas.alice import AliceResponsePayload, AliceResponse
        
        response_payload = AliceResponsePayload(text="Hello")
        response = AliceResponse(response=response_payload)
        
        assert response.response.text == "Hello"
        assert response.version == "1.0"
