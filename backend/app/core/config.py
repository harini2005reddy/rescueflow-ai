
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    APP_NAME: str = "RescueFlow AI"
    ENVIRONMENT: str = "development"

    # TMS configuration
    TMS_BASE_URL: str = "https://d2fx6o52qv8n2b.cloudfront.net"
    TMS_API_KEY: str = ""
    TMS_TIMEOUT: float = 15.0
    TMS_MAX_RETRIES: int = 3

    # PostgreSQL configuration
    DB_HOST: str = "localhost"
    DB_PORT: int = 5432
    DB_NAME: str = "rescueflow"
    DB_USER: str = "rescueflow_user"
    DB_PASSWORD: str = ""
    LLM_API_KEY: str = ""
    LLM_BASE_URL: str = "https://api.groq.com/openai/v1"
    LLM_MODEL: str = "openai/gpt-oss-20b"
    LLM_PROVIDER: str = "groq"
        # Reminder configuration
    REMINDER_ENABLED: bool = True
    REMINDER_DELAY_SECONDS: int = 86400
    REMINDER_POLL_INTERVAL_SECONDS: int = 30

    # Automatic NDR discovery
    NDR_POLLING_ENABLED: bool = False
    NDR_POLL_INTERVAL_SECONDS: int = 300
    NDR_POLL_BATCH_SIZE: int = 5
    NDR_POLL_MAX_PAGES: int = 5
    NDR_POLL_ADMIN_KEY: str = ""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
            # Reminder configuration

    )


settings = Settings()
