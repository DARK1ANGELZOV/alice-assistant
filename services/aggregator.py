import logging
from sqlalchemy.ext.asyncio import AsyncSession
from config import settings
from repositories.note_repo import NoteRepository
from repositories.protocol_repo import ProtocolRepository
from clients.gigachat import GigaChatClient
from clients.telegram import TelegramClient

logger = logging.getLogger(__name__)


class TelegramDeliveryError(RuntimeError):
    pass


class ProtocolAggregatorService:
    def __init__(self, db_session: AsyncSession):
        self.repo = NoteRepository(db_session)
        self.protocol_repo = ProtocolRepository(db_session)
        self.chat_client = GigaChatClient()
        self.telegram_client = TelegramClient()

    async def aggregate_day_to_protocol(self, user_id: str) -> str:
        """
        Агрегирует заметки за день в структурированный протокол и отправляет в Telegram
        
        Args:
            user_id: ID пользователя
            
        Returns:
            JSON-строка протокола
        """
        notes = await self.repo.get_notes_for_today(user_id)

        if not notes:
            empty_protocol = '{"tasks": [], "ideas": [], "status": "Заметок за сегодня нет"}'
            logger.info(f"Заметок для пользователя {user_id} не найдено")
            return empty_protocol

        full_text = "\n".join([f"[{n.created_at.strftime('%H:%M')}] {n.text}" for n in notes])
        
        try:
            json_protocol = await self.chat_client.generate_structured_protocol(full_text)
            await self.protocol_repo.add_protocol(user_id, json_protocol)
            logger.info(f"Протокол успешно сгенерирован для пользователя {user_id}")
            
            # Интеграция с Telegram: отправляем протокол Эльдару
            telegram_sent = await self.telegram_client.send_protocol_notification(
                chat_id=settings.TELEGRAM_CHAT_ID,
                protocol_json=json_protocol
            )
            
            if telegram_sent:
                logger.info(f"Протокол отправлен в Telegram для пользователя {user_id}")
            else:
                raise TelegramDeliveryError("Не удалось отправить протокол в Telegram")
            
            return json_protocol
            
        except Exception as e:
            logger.error(f"Ошибка при агрегации протокола для пользователя {user_id}: {e}")
            raise
