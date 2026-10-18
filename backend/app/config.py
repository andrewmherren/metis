from functools import lru_cache

from pydantic import SecretStr
from pydantic_settings import BaseSettings

from app.domain import AuthProviderName, GaugeName, LLMProvider, PaymentsName


class ConfigError(ValueError):
    """Required configuration is missing or inconsistent."""


class Settings(BaseSettings):
    """App configuration, read from environment variables (see docker-compose.yml and .env)."""

    app_name: str  # APP_NAME in .env; the product name is TBD, so it's never hardcoded
    database_url: str = "postgresql+psycopg://app:app@db:5432/app"

    # LLM provider and models. Secrets are SecretStr so they stay out of reprs and logs.
    llm_provider: LLMProvider = "anthropic"
    # Which task uses which model: app/llm/profiles.py (TECH_SPEC D32).
    smart_model: str | None = None  # provider default if unset (required for some)
    fast_model: str | None = None  # provider default if unset, else smart_model
    model_profile: str = "mixed"  # the profile everyone gets
    model_profile_trial: str = ""  # e.g. "fast:10": 10% of learners get "fast"
    # Lessons cite real sources found by web search (TECH_SPEC D33). Off: no searches and no
    # citations. Needs a provider with web search (anthropic); others just don't cite.
    citations: bool = True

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
    # Revise placement after each lesson learned (TECH_SPEC D24); False: only the one-time
    # placement assessment places the learner.
    continuous_placement: bool = True

    # Learning gauge and retrieval checks (TECH_SPEC D26)
    load_gauge: GaugeName = "signals"  # LoadGauge implementation
    daily_study_minutes: int = 180  # prior for a day's high-effort study (2-4 hours)
    retrieve_every_n_lessons: int = 4  # RetrievalPolicy, when the gauge is green

    # Audit trail (TECH_SPEC D20). How much is recorded is each learner's own setting (D27).
    audit_retention_days: int = 14
    security_retention_days: int = 365  # the security log (review S8)
    anonymous_retention_days: int = 90  # idle anonymous learners and their maps (review B6)

    # Accounts (TECH_SPEC D27). Sign-in is an OIDC provider; "none" means anonymous only.
    auth_provider: AuthProviderName = "none"
    oidc_issuer: str = ""  # the `iss` in tokens, e.g. http://localhost:8080/realms/teacher
    oidc_client_id: str = ""  # the public (PKCE) client the frontend signs in with
    oidc_jwks_url: str = ""  # signing keys; defaults to the provider's path under the issuer
    anonymous_max_curricula: int = 2
    account_max_curricula: int = 20
    cookie_secure: bool = False  # True when served over HTTPS (anything but local dev)

    # Spend and load limits (review S1, S2). Costs in US dollars per UTC day.
    anonymous_daily_usd: float = 0.50
    account_daily_usd: float = 5.00
    daily_budget_usd: float = 20.00  # the whole app; past it every model call is refused
    model_calls_in_flight: int = 1  # model-calling requests per learner at once
    writes_per_minute_per_ip: int = 30  # state-changing requests; 0 turns the limit off
    llm_timeout_seconds: float = 120.0
    research_timeout_seconds: float = 180.0
    llm_max_retries: int = 1
    payments: PaymentsName = "none"


@lru_cache
def get_settings() -> Settings:
    return Settings()  # pyright: ignore[reportCallIssue]  (required fields come from the env)
