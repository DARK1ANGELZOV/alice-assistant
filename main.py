import asyncio
import logging
from contextlib import asynccontextmanager, suppress
from fastapi import FastAPI, Depends, HTTPException, Response, status
from config import settings
from database import engine, Base, get_db
from schemas.alice import AliceRequest, AliceResponse, AliceResponsePayload
from repositories.note_repo import NoteRepository
from services.aggregator import ProtocolAggregatorService, TelegramDeliveryError
from services.telegram_bot import TelegramBotService

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logging.getLogger("httpx").setLevel(logging.WARNING)
logger = logging.getLogger(__name__)

PROTOCOL_COMMANDS = {
    "сформируй протокол",
    "итоги дня",
    "собери задачи",
    "собери протокол",
    "сформировать протокол",
}

@asynccontextmanager
async def lifespan(app: FastAPI):
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    logger.info("Database initialized")

    bot_service = TelegramBotService()
    bot_task = None
    if settings.TELEGRAM_POLLING_ENABLED:
        bot_task = asyncio.create_task(bot_service.run())
        logger.info("Telegram bot polling started")

    try:
        yield
    finally:
        if bot_task:
            await bot_service.stop()
            bot_task.cancel()
            with suppress(asyncio.CancelledError):
                await bot_task
    await engine.dispose()
    logger.info("Database connections closed")

app = FastAPI(title="Yandex Alice Enterprise Assistant", lifespan=lifespan)

@app.get("/", tags=["diagnostics"])
async def root():
    return {
        "service": app.title,
        "status": "ok",
        "webhook": "/webhook/alice",
        "webhook_method": "POST",
        "docs": "/docs",
    }

@app.get("/health", tags=["diagnostics"])
async def health():
    return {"status": "ok"}

@app.get("/favicon.ico", include_in_schema=False)
async def favicon():
    return Response(status_code=status.HTTP_204_NO_CONTENT)

@app.get("/webhook/alice", tags=["diagnostics"])
async def alice_webhook_info():
    return {
        "status": "ok",
        "message": "Webhook is available. Yandex Alice must send POST requests to this URL.",
        "method": "POST",
    }

@app.post("/webhook/alice", response_model=AliceResponse)
async def alice_webhook(request: AliceRequest, db=Depends(get_db)):
    user_id = request.session.user_id
    command_text = request.request.command.strip()
    normalized_command = command_text.casefold().rstrip(".!?")
    logger.info("Alice request received from user_id: %s", user_id)
    
    # Слой безопасности: при включенном ограничении обрабатываем запросы только от Ильдара Ильдусовича
    if settings.RESTRICT_TO_ALLOWED_USER and user_id != settings.ALLOWED_USER_ID:
        logger.warning(f"Попытка несанкционированного доступа от user_id: {user_id}")
        return AliceResponse(
            response=AliceResponsePayload(text="Доступ ограничен. Этот навык является приватным.")
        )
    
    # 1. Открытие навыка
    if not command_text:
        return AliceResponse(
            response=AliceResponsePayload(text="Приветствую, Ильдар Ильдусович. Слушаю ваши заметки. Когда закончите, скажите 'Сформируй протокол'.")
        )

    # 2. Триггер агрегации
    if normalized_command in PROTOCOL_COMMANDS:
        aggregator = ProtocolAggregatorService(db)
        try:
            await aggregator.aggregate_day_to_protocol(user_id)
            return AliceResponse(
                response=AliceResponsePayload(text="Протокол успешно сформирован.")
            )
        except TelegramDeliveryError:
            return AliceResponse(
                response=AliceResponsePayload(
                    text="Протокол сформирован, но не удалось отправить его в Telegram. Проверьте токен бота."
                )
            )
        except Exception as e:
            logger.error(f"Ошибка агрегации: {e}")
            return AliceResponse(
                response=AliceResponsePayload(text="Не удалось собрать протокол из-за ошибки сервиса.")
            )

    # 3. Логирование новой заметки
    repo = NoteRepository(db)
    try:
        await repo.add_note(user_id=user_id, text=command_text)
        return AliceResponse(response=AliceResponsePayload(text="Записал."))
    except Exception as e:
        logger.error(f"Ошибка сохранения заметки: {e}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="DB Error")


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("main:app", host="0.0.0.0", port=8000)
