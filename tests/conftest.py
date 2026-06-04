import pytest
import asyncio
import pytest_asyncio
from typing import AsyncGenerator
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker
from sqlalchemy.pool import StaticPool
from httpx import AsyncClient, ASGITransport

from main import app
from database import Base, get_db
from config import settings

settings.RESTRICT_TO_ALLOWED_USER = True


@pytest.fixture(scope="session")
def event_loop():
    """Создает event loop для тестовой сессии"""
    loop = asyncio.get_event_loop_policy().new_event_loop()
    yield loop
    loop.close()


@pytest_asyncio.fixture
async def test_db() -> AsyncGenerator[AsyncSession, None]:
    """
    Фикстура для асинхронной базы данных в памяти (SQLite)
    Создает все таблицы и откатывает их после теста
    """
    # Создаем в памяти SQLite БД
    test_engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        echo=False,
    )

    # Создаем все таблицы
    async with test_engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    # Создаем асинхронную сессию
    async_session = async_sessionmaker(
        test_engine,
        class_=AsyncSession,
        expire_on_commit=False,
        autocommit=False,
        autoflush=False,
    )

    async with async_session() as session:
        yield session
        await session.rollback()

    # Закрываем соединение
    await test_engine.dispose()


@pytest_asyncio.fixture
async def test_client(test_db: AsyncSession) -> AsyncGenerator[AsyncClient, None]:
    """
    Фикстура для тестирования эндпоинтов FastAPI
    Переопределяет зависимость get_db на тестовую БД
    """
    async def override_get_db():
        try:
            yield test_db
            # Коммитим данные после каждого теста
            await test_db.commit()
        except Exception:
            await test_db.rollback()
            raise

    app.dependency_overrides[get_db] = override_get_db

    # Используем ASGITransport для правильного подключения к приложению
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        yield client

    # Очищаем переопределения
    app.dependency_overrides.clear()


@pytest.fixture
def mock_gigachat_response():
    """Mock ответ от GigaChat API"""
    return {
        "choices": [
            {
                "message": {
                    "content": '{"tasks": [{"title": "Тестовая задача", "context": "Контекст задачи", "assignee": "Эльдар"}], "ideas": ["Идея 1", "Идея 2"], "status": "Выполнено"}'
                }
            }
        ]
    }


@pytest.fixture
def mock_telegram_response():
    """Mock ответ от Telegram Bot API"""
    return {
        "ok": True,
        "result": {
            "message_id": 123,
            "date": 1234567890,
            "chat": {"id": 12345, "type": "private"}
        }
    }


@pytest.fixture
def alice_request_payload():
    """Тестовый payload запроса от Яндекс.Алисы"""
    return {
        "meta": {
            "locale": "ru-RU",
            "timezone": "Europe/Moscow",
            "client_id": "test_client"
        },
        "request": {
            "command": "Добавь задачу",
            "original_utterance": "Добавь задачу",
            "nlu": {
                "tokens": ["добавь", "задачу"]
            }
        },
        "session": {
            "session_id": "test_session_123",
            "user_id": "test_user_id",
            "skill_id": "test_skill_id",
            "new": False
        },
        "version": "1.0"
    }
