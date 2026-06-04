import json
from unittest.mock import AsyncMock

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from repositories.protocol_repo import ProtocolRepository
from services.telegram_bot import TelegramBotService


@pytest.mark.asyncio
async def test_protocol_repository_stores_latest(test_db: AsyncSession):
    repo = ProtocolRepository(test_db)
    await repo.add_protocol("owner", json.dumps({"tasks": [{"title": "Первая"}]}))
    await repo.add_protocol("owner", json.dumps({"tasks": [{"title": "Вторая"}]}))
    await test_db.commit()

    latest = await repo.get_latest("owner")

    assert latest is not None
    assert json.loads(latest.content_json)["tasks"][0]["title"] == "Вторая"


@pytest.mark.asyncio
async def test_protocol_repository_deletes_owner_data(test_db: AsyncSession):
    repo = ProtocolRepository(test_db)
    await repo.add_protocol("owner", '{"tasks": []}')
    await repo.add_protocol("other", '{"tasks": []}')
    await test_db.commit()

    deleted = await repo.delete_all("owner")
    await test_db.commit()

    assert deleted == 1
    assert await repo.get_latest("owner") is None
    assert await repo.get_latest("other") is not None


@pytest.mark.asyncio
async def test_bot_ignores_unauthorized_chat():
    bot = TelegramBotService()
    bot.client.send_message = AsyncMock(return_value=True)

    await bot.handle_update(
        {"update_id": 1, "message": {"chat": {"id": 123}, "text": "/start"}}
    )

    bot.client.send_message.assert_not_awaited()


@pytest.mark.asyncio
async def test_bot_opens_menu_for_owner():
    bot = TelegramBotService()
    bot.client.send_message = AsyncMock(return_value=True)

    await bot.handle_update(
        {
            "update_id": 1,
            "message": {"chat": {"id": int(bot.owner_chat_id)}, "text": "/start"},
        }
    )

    bot.client.send_message.assert_awaited_once()
    assert "Главное меню" in bot.client.send_message.await_args.args[1]


@pytest.mark.asyncio
async def test_bot_accepts_note_input_from_owner():
    bot = TelegramBotService()
    bot.client.send_message = AsyncMock(return_value=True)
    bot.add_note = AsyncMock()
    owner_message = {"chat": {"id": int(bot.owner_chat_id)}}

    await bot.handle_update(
        {"update_id": 1, "message": {**owner_message, "text": "Добавить заметку"}}
    )
    await bot.handle_update(
        {"update_id": 2, "message": {**owner_message, "text": "Новая идея"}}
    )

    bot.add_note.assert_awaited_once_with("Новая идея")
