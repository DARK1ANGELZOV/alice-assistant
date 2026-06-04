import asyncio
import json
import logging

from clients.telegram import TelegramClient
from config import settings
from database import async_session
from repositories.note_repo import NoteRepository
from repositories.protocol_repo import ProtocolRepository
from services.aggregator import ProtocolAggregatorService, TelegramDeliveryError

logger = logging.getLogger(__name__)


MAIN_MENU = {
    "keyboard": [
        [{"text": "Задачи"}, {"text": "Идеи"}],
        [{"text": "Заметки сегодня"}, {"text": "Последний протокол"}],
        [{"text": "Добавить заметку"}, {"text": "Сформировать протокол"}],
        [{"text": "Статус"}],
        [{"text": "Очистить данные"}],
    ],
    "resize_keyboard": True,
    "is_persistent": True,
}

CLEAR_CONFIRMATION_MENU = {
    "keyboard": [
        [{"text": "Подтвердить очистку"}, {"text": "Отмена"}],
    ],
    "resize_keyboard": True,
    "one_time_keyboard": True,
}

NOTE_INPUT_MENU = {
    "keyboard": [[{"text": "Отмена"}]],
    "resize_keyboard": True,
    "one_time_keyboard": True,
}


class TelegramBotService:
    def __init__(self):
        self.client = TelegramClient()
        self.owner_chat_id = self.client.allowed_chat_id
        self.owner_user_id = settings.ALLOWED_USER_ID
        self._running = False
        self._pending_clear: set[str] = set()
        self._pending_note: set[str] = set()

    async def run(self) -> None:
        self._running = True
        try:
            await self.client.initialize_polling()
            await self.send_menu("Сервис запущен. Все управление доступно через меню.")
        except Exception as exc:
            logger.error("Не удалось инициализировать Telegram-бота: %s", type(exc).__name__)

        offset: int | None = None
        while self._running:
            try:
                updates = await self.client.get_updates(offset=offset)
                for update in updates:
                    offset = update["update_id"] + 1
                    await self.handle_update(update)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.error("Ошибка Telegram polling: %s", type(exc).__name__)
                await asyncio.sleep(3)

    async def stop(self) -> None:
        self._running = False

    async def handle_update(self, update: dict) -> None:
        message = update.get("message") or update.get("edited_message")
        if not message:
            return

        chat_id = self.client._normalize_chat_id(message.get("chat", {}).get("id", ""))
        if chat_id != self.owner_chat_id:
            logger.warning("Telegram update from unauthorized chat %s ignored", chat_id)
            return

        text = str(message.get("text", "")).strip()
        command = text.split("@", 1)[0].casefold()

        if chat_id in self._pending_note and command != "отмена":
            await self.add_note(text)
            return

        if command in {"/start", "/menu", "меню", "отмена"}:
            self._pending_clear.discard(chat_id)
            self._pending_note.discard(chat_id)
            await self.send_menu()
        elif command in {"/tasks", "задачи"}:
            await self.send_tasks()
        elif command in {"/ideas", "идеи"}:
            await self.send_ideas()
        elif command in {"/notes", "заметки сегодня"}:
            await self.send_notes()
        elif command in {"/latest", "последний протокол"}:
            await self.send_latest_protocol()
        elif command in {"/protocol", "сформировать протокол"}:
            await self.generate_protocol()
        elif command in {"/add", "добавить заметку"}:
            self._pending_note.add(chat_id)
            await self._send(
                "Отправьте текст заметки одним сообщением.",
                reply_markup=NOTE_INPUT_MENU,
            )
        elif command in {"/status", "статус"}:
            await self.send_status()
        elif command in {"/clear", "очистить данные"}:
            self._pending_clear.add(chat_id)
            await self._send(
                "Удалить все заметки и сохраненные протоколы? Это действие нельзя отменить.",
                reply_markup=CLEAR_CONFIRMATION_MENU,
            )
        elif command == "подтвердить очистку" and chat_id in self._pending_clear:
            await self.clear_data()
        else:
            await self.send_menu("Команда не распознана.")

    async def send_menu(self, prefix: str | None = None) -> None:
        text = (
            "Главное меню\n\n"
            "Здесь можно посмотреть задачи, идеи и заметки, сформировать новый "
            "протокол, добавить заметку или очистить данные."
        )
        if prefix:
            text = f"{prefix}\n\n{text}"
        await self._send(text, reply_markup=MAIN_MENU)

    async def send_tasks(self) -> None:
        protocol = await self._get_latest_protocol_data()
        tasks = protocol.get("tasks", []) if protocol else []
        if not tasks:
            await self._send("Актуальных задач пока нет.", reply_markup=MAIN_MENU)
            return

        lines = ["Актуальные задачи:"]
        for index, task in enumerate(tasks, 1):
            title = task.get("title", "Без названия")
            context = task.get("context", "")
            assignee = task.get("assignee", "")
            lines.append(f"\n{index}. {title}")
            if context:
                lines.append(f"Контекст: {context}")
            if assignee:
                lines.append(f"Исполнитель: {assignee}")
        await self._send_long("\n".join(lines))

    async def send_ideas(self) -> None:
        protocol = await self._get_latest_protocol_data()
        ideas = protocol.get("ideas", []) if protocol else []
        if not ideas:
            await self._send("Сохраненных идей пока нет.", reply_markup=MAIN_MENU)
            return

        text = "Актуальные идеи:\n\n" + "\n".join(
            f"{index}. {idea}" for index, idea in enumerate(ideas, 1)
        )
        await self._send_long(text)

    async def send_notes(self) -> None:
        async with async_session() as session:
            notes = await NoteRepository(session).get_notes_for_today(self.owner_user_id)

        if not notes:
            await self._send("Сегодняшних заметок пока нет.", reply_markup=MAIN_MENU)
            return

        text = "Заметки за сегодня:\n\n" + "\n".join(
            f"{index}. {note.text}" for index, note in enumerate(notes, 1)
        )
        await self._send_long(text)

    async def send_latest_protocol(self) -> None:
        protocol = await self._get_latest_protocol_data()
        if not protocol:
            await self._send("Сформированных протоколов пока нет.", reply_markup=MAIN_MENU)
            return

        lines = ["Последний протокол:"]
        tasks = protocol.get("tasks", [])
        ideas = protocol.get("ideas", [])
        status = protocol.get("status")

        if tasks:
            lines.append("\nЗадачи:")
            lines.extend(f"{index}. {task.get('title', 'Без названия')}" for index, task in enumerate(tasks, 1))
        if ideas:
            lines.append("\nИдеи:")
            lines.extend(f"{index}. {idea}" for index, idea in enumerate(ideas, 1))
        if status:
            lines.append(f"\nСтатус: {status}")

        await self._send_long("\n".join(lines))

    async def generate_protocol(self) -> None:
        await self._send("Формирую протокол, это может занять несколько секунд.")
        async with async_session() as session:
            notes = await NoteRepository(session).get_notes_for_today(self.owner_user_id)
            if not notes:
                await self._send("Сегодняшних заметок пока нет.", reply_markup=MAIN_MENU)
                return

            try:
                await ProtocolAggregatorService(session).aggregate_day_to_protocol(
                    self.owner_user_id
                )
                await session.commit()
            except TelegramDeliveryError:
                await session.commit()
                await self._send(
                    "Протокол сформирован, но не удалось отправить его в Telegram.",
                    reply_markup=MAIN_MENU,
                )
                return
            except Exception:
                await session.rollback()
                logger.exception("Не удалось сформировать протокол из Telegram-меню")
                await self._send(
                    "Не удалось сформировать протокол. Попробуйте позже.",
                    reply_markup=MAIN_MENU,
                )
                return

        await self._send("Протокол обновлен.", reply_markup=MAIN_MENU)

    async def add_note(self, text: str) -> None:
        if not text:
            await self._send("Пустую заметку сохранить нельзя.", reply_markup=NOTE_INPUT_MENU)
            return

        async with async_session() as session:
            await NoteRepository(session).add_note(self.owner_user_id, text)
            await session.commit()

        self._pending_note.discard(self.owner_chat_id)
        await self._send("Заметка сохранена.", reply_markup=MAIN_MENU)

    async def send_status(self) -> None:
        async with async_session() as session:
            notes = await NoteRepository(session).get_notes_for_today(self.owner_user_id)
            protocol = await ProtocolRepository(session).get_latest(self.owner_user_id)

        text = (
            "Статус сервиса: работает\n"
            f"Заметок за сегодня: {len(notes)}\n"
            f"Сформированный протокол: {'есть' if protocol else 'нет'}\n"
            f"Разрешенный Telegram ID: {self.owner_chat_id}"
        )
        await self._send(text, reply_markup=MAIN_MENU)

    async def clear_data(self) -> None:
        async with async_session() as session:
            notes_deleted = await NoteRepository(session).delete_all(self.owner_user_id)
            protocols_deleted = await ProtocolRepository(session).delete_all(
                self.owner_user_id
            )
            await session.commit()

        self._pending_clear.discard(self.owner_chat_id)
        await self._send(
            f"Данные очищены. Удалено заметок: {notes_deleted}, протоколов: {protocols_deleted}.",
            reply_markup=MAIN_MENU,
        )

    async def _get_latest_protocol_data(self) -> dict | None:
        async with async_session() as session:
            protocol = await ProtocolRepository(session).get_latest(self.owner_user_id)
        return json.loads(protocol.content_json) if protocol else None

    async def _send(
        self,
        text: str,
        reply_markup: dict | None = None,
    ) -> bool:
        return await self.client.send_message(
            self.owner_chat_id,
            text,
            parse_mode=None,
            reply_markup=reply_markup,
        )

    async def _send_long(self, text: str) -> None:
        chunks = [text[index : index + 3900] for index in range(0, len(text), 3900)]
        for index, chunk in enumerate(chunks):
            await self._send(chunk, reply_markup=MAIN_MENU if index == len(chunks) - 1 else None)
