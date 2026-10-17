from functools import lru_cache

from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    """App configuration, read from environment variables (see docker-compose.yml and .env)."""

    app_name: str  # APP_NAME in .env; the product name is TBD, so it's never hardcoded
    database_url: str = "postgresql+psycopg://app:app@db:5432/app"


@lru_cache
def get_settings() -> Settings:
    return Settings()
