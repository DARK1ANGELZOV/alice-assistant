from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    GIGACHAT_CREDENTIALS: str
    GIGACHAT_ID: str
    GIGACHAT_SCOPE: str = "GIGACHAT_API_PERS"
    DATABASE_URL: str = "sqlite+aiosqlite:///./assistant.db"
    ALLOWED_USER_ID: str
    RESTRICT_TO_ALLOWED_USER: bool = False
    TELEGRAM_BOT_TOKEN: str
    TELEGRAM_CHAT_ID: str
    TELEGRAM_POLLING_ENABLED: bool = True
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")

settings = Settings()
