from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    database_url: str = "postgresql+asyncpg://postgres:postgres@localhost:5432/subscriptions"
    database_url_sync: str = "postgresql://postgres:postgres@localhost:5432/subscriptions"

    model_config = {"env_file": ".env", "env_file_encoding": "utf-8"}


settings = Settings()
