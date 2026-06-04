import httpx
import json
import logging
from typing import Optional
from config import settings

logger = logging.getLogger(__name__)


class TelegramClient:
    """Асинхронный клиент для отправки сообщений в Telegram Bot API"""

    def __init__(self):
        self.bot_token = settings.TELEGRAM_BOT_TOKEN
        self.api_url = f"https://api.telegram.org/bot{self.bot_token}"
        self.allowed_chat_id = self._normalize_chat_id(settings.TELEGRAM_CHAT_ID)

    @staticmethod
    def _normalize_chat_id(chat_id: str) -> str:
        return "".join(str(chat_id).split())

    async def send_message(
        self,
        chat_id: str,
        text: str,
        parse_mode: str | None = "Markdown",
        reply_markup: dict | None = None,
    ) -> bool:
        """
        Отправляет текстовое сообщение в Telegram
        
        Args:
            chat_id: ID чата для отправки
            text: Текст сообщения
            parse_mode: Режим парсинга (Markdown по умолчанию)
            
        Returns:
            True если отправлено успешно, False в случае ошибки
        """
        normalized_chat_id = self._normalize_chat_id(chat_id)
        if normalized_chat_id != self.allowed_chat_id:
            logger.warning("Отправка в Telegram-чат %s запрещена", normalized_chat_id)
            return False

        try:
            payload = {
                "chat_id": normalized_chat_id,
                "text": text,
            }
            if parse_mode:
                payload["parse_mode"] = parse_mode
            if reply_markup:
                payload["reply_markup"] = reply_markup

            async with httpx.AsyncClient(timeout=10.0) as client:
                response = await client.post(
                    f"{self.api_url}/sendMessage",
                    json=payload
                )
                response.raise_for_status()
                result = response.json()

                if result.get("ok"):
                    logger.info(f"Сообщение успешно отправлено в чат {normalized_chat_id}")
                    return True
                else:
                    error_msg = result.get("description", "Неизвестная ошибка")
                    logger.error(f"Ошибка Telegram API: {error_msg}")
                    return False

        except httpx.HTTPStatusError as e:
            logger.error(
                "Telegram API вернул HTTP %s: %s",
                e.response.status_code,
                e.response.text,
            )
            return False
        except httpx.RequestError as e:
            logger.error("Ошибка соединения с Telegram API: %s", type(e).__name__)
            return False
        except Exception as e:
            logger.error("Неожиданная ошибка при отправке сообщения в Telegram: %s", type(e).__name__)
            return False

    async def get_updates(self, offset: int | None = None, timeout: int = 25) -> list[dict]:
        payload: dict[str, int] = {"timeout": timeout}
        if offset is not None:
            payload["offset"] = offset

        async with httpx.AsyncClient(timeout=timeout + 5.0) as client:
            response = await client.post(f"{self.api_url}/getUpdates", json=payload)
            response.raise_for_status()
            result = response.json()
            return result.get("result", []) if result.get("ok") else []

    async def initialize_polling(self) -> None:
        commands = [
            {"command": "start", "description": "Открыть меню"},
            {"command": "menu", "description": "Показать главное меню"},
            {"command": "add", "description": "Добавить заметку"},
            {"command": "tasks", "description": "Показать задачи"},
            {"command": "ideas", "description": "Показать идеи"},
            {"command": "notes", "description": "Заметки за сегодня"},
            {"command": "latest", "description": "Последний протокол"},
            {"command": "protocol", "description": "Сформировать протокол"},
            {"command": "status", "description": "Статус сервиса"},
            {"command": "clear", "description": "Очистить данные"},
        ]
        async with httpx.AsyncClient(timeout=10.0) as client:
            webhook_response = await client.post(
                f"{self.api_url}/deleteWebhook",
                json={"drop_pending_updates": False},
            )
            webhook_response.raise_for_status()
            commands_response = await client.post(
                f"{self.api_url}/setMyCommands",
                json={"commands": commands},
            )
            commands_response.raise_for_status()

    async def send_protocol_notification(
        self, chat_id: str, protocol_json: str
    ) -> bool:
        """
        Парсит JSON-протокол и отправляет красиво оформленное Markdown-сообщение
        
        Args:
            chat_id: ID чата для отправки (обычно ID Эльдара Ильдусовича)
            protocol_json: JSON-строка протокола от GigaChat
            
        Returns:
            True если отправлено успешно, False в случае ошибки
        """
        try:
            protocol_data = json.loads(protocol_json)
        except json.JSONDecodeError as e:
            logger.error(f"Ошибка парсинга JSON протокола: {e}")
            logger.error(f"Полученный JSON: {protocol_json}")
            return False

        try:
            markdown_text = self._format_protocol_to_markdown(protocol_data)
            return await self.send_message(chat_id, markdown_text, parse_mode="Markdown")

        except Exception as e:
            logger.error(f"Ошибка при форматировании протокола: {e}")
            return False

    def _format_protocol_to_markdown(self, protocol_data: dict) -> str:
        """
        Преобразует данные протокола в красивый Markdown-текст с эмодзи
        
        Args:
            protocol_data: Словарь с данными протокола
            
        Returns:
            Отформатированная строка Markdown
        """
        lines = ["📋 *Итоги дня и задачи*\n"]

        # Секция задач
        tasks = protocol_data.get("tasks", [])
        if tasks:
            lines.append("*📌 Задачи:*")
            for idx, task in enumerate(tasks, 1):
                title = task.get("title", "Без названия")
                context = task.get("context", "")
                assignee = task.get("assignee", "Не назначен")

                lines.append(f"  {idx}. *{title}*")
                lines.append(f"     👤 Исполнитель: {assignee}")
                if context:
                    lines.append(f"     📝 Контекст: {context}")
            lines.append("")

        # Секция идей
        ideas = protocol_data.get("ideas", [])
        if ideas:
            lines.append("*💡 Идеи и инсайты:*")
            for idx, idea in enumerate(ideas, 1):
                lines.append(f"  {idx}. {idea}")
            lines.append("")

        # Статус
        status = protocol_data.get("status", "")
        if status:
            lines.append(f"*Статус:* {status}")

        return "\n".join(lines)
