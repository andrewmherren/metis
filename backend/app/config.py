from functools import lru_cache
from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings

# "fake" returns canned responses with no model (UI development and e2e tests).
LLMProvider = Literal["anthropic", "openai", "ollama", "fake"]


class ConfigError(ValueError):
    """Required configuration is missing or inconsistent."""


class Settings(BaseSettings):
    """App configuration, read from environment variables (see docker-compose.yml and .env)."""

    app_name: str  # APP_NAME in .env; the product name is TBD, so it's never hardcoded
    database_url: str = "postgresql+psycopg://app:app@db:5432/app"

    # LLM provider and models. Secrets are SecretStr so they stay out of reprs and logs.
    llm_provider: LLMProvider = "anthropic"
    tutor_model: str | None = None  # concept graphs and lessons; provider default if unset
    grader_model: str | None = None  # grading; falls back to tutor_model

    anthropic_api_key: SecretStr | None = None

    openai_api_key: SecretStr | None = None
    openai_base_url: str | None = None  # for other OpenAI-compatible hosts
    openai_reasoning_effort: bool = False  # send reasoning_effort (reasoning models only)

    # Default: Ollama installed on the host machine, reached from inside the container.
    ollama_base_url: str = "http://host.docker.internal:11434/v1"

    # Seconds between streamed concepts with the fake provider, so the map visibly grows.
    fake_stream_delay: float = 0.8

    # Learning path (TECH_SPEC D17)
    verify_every_n_lessons: int = 3  # VerificationCadence
    max_check_follow_ups: int = 2  # follow-up questions in a knowledge-check conversation
    max_probes: int = 4  # prerequisite questions before teaching a learner-chosen concept


@lru_cache
def get_settings() -> Settings:
    return Settings()
