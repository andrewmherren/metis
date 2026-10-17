from functools import lru_cache

from pydantic import SecretStr
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    """App configuration, read from environment variables (see docker-compose.yml and .env)."""

    app_name: str  # APP_NAME in .env; the product name is TBD, so it's never hardcoded
    database_url: str = "postgresql+psycopg://app:app@db:5432/app"

    # LLM. SecretStr keeps the key out of reprs and logs.
    anthropic_api_key: SecretStr | None = None
    tutor_model: str = "claude-opus-5-5"  # concept graphs and lessons
    grader_model: str = "claude-opus-5-5"  # grading; a cheaper model can be set via env


@lru_cache
def get_settings() -> Settings:
    return Settings()
