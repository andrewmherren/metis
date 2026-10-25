"""App configuration, read from environment variables (docker-compose.yml, .env; the
template with every setting explained is env.example).

Grouped by concern below (review A6). `ENVIRONMENT=prod` turns on safe defaults and refuses
to start on combinations that are only fine in development: no sign-in, the fake model,
insecure cookies, no rate limit, or any host allowed.
"""

from functools import lru_cache
from typing import Literal, Self

from pydantic import SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings

from app.domain import (
    AuthProviderName,
    GaugeName,
    LessonChecksName,
    LLMProvider,
    PaymentsName,
    PersonalInfoCheckName,
    PersonalInfoDeepCheckName,
)

Environment = Literal["dev", "prod"]
_DEV_SECRETS_KEY = "development only: not a secret"


class ConfigError(ValueError):
    """Required configuration is missing or inconsistent."""


class Settings(BaseSettings):
    # --- the app ---
    app_name: str  # APP_NAME in .env; the product name is TBD, so it's never hardcoded
    environment: Environment = "dev"
    database_url: str = "postgresql+psycopg://app:app@db:5432/app"
    # Host names the API answers to (comma-separated). "*" only in development.
    allowed_hosts: str = "*"
    # Where the client's address comes from (the per-address write limit): the connection
    # itself (development), or CloudFront's CloudFront-Viewer-Address header (TECH_SPEC D41).
    # "cloudfront" is only safe when nothing but CloudFront can reach the app.
    client_address_from: Literal["direct", "cloudfront"] = "direct"
    # Shared with the sign-in provider's sign-up check (Cognito's pre sign-up Lambda, D45):
    # it asks the API whether an email may sign up while the app is invite only. Empty: off.
    internal_secret: SecretStr | None = None
    # Encrypts secrets entered in the admin dashboard (TECH_SPEC D42). Development falls
    # back to a fixed, public key; production refuses to start without a real one.
    secrets_key: SecretStr | None = None
    # Only invited, verified emails and admins may use the app (D38). The admin dashboard
    # can change this and the other knobs in app/runtime.py while the app runs.
    invite_only: bool = False

    # --- models (TECH_SPEC D7, D32, D33). Secrets are SecretStr: out of reprs and logs ---
    llm_provider: LLMProvider = "anthropic"
    smart_model: str | None = None  # provider default if unset (required for some)
    fast_model: str | None = None  # provider default if unset, else smart_model
    model_profile: str = "mixed"  # the profile everyone gets (app/llm/profiles.py)
    citations: bool = True  # lessons cite sources found by web search (anthropic only)
    anthropic_api_key: SecretStr | None = None
    openai_api_key: SecretStr | None = None
    # Other OpenAI-compatible hosts. Infrastructure only, never a dashboard knob: the stored
    # key goes wherever this points (review S18). https in prod.
    openai_base_url: str | None = None
    openai_reasoning_effort: bool = False  # send reasoning_effort (reasoning models only)
    ollama_base_url: str = "http://host.docker.internal:11434/v1"  # Ollama on the host
    fake_stream_delay: float = 0.8  # seconds between streamed concepts with the fake model
    llm_timeout_seconds: float = 120.0
    research_timeout_seconds: float = 180.0
    llm_max_retries: int = 1

    # --- teaching (TECH_SPEC D17, D24, D26) ---
    verify_every_n_lessons: int = 3  # VerificationCadence
    max_check_follow_ups: int = 2  # follow-up questions in a knowledge-check conversation
    lesson_checks: LessonChecksName = "key_points"  # how many questions, when it passes (D65)
    max_probes: int = 4  # prerequisite questions before teaching a learner-chosen concept
    continuous_placement: bool = True  # revise placement after each lesson learned
    load_gauge: GaugeName = "signals"  # LoadGauge implementation
    daily_study_minutes: int = 180  # prior for a day's high-effort study (2-4 hours)
    retrieve_every_n_lessons: int = 4  # early reviews (RetrievalPolicy), when the gauge is green

    # --- accounts and sign-in (TECH_SPEC D27); "none": anonymous only ---
    auth_provider: AuthProviderName = "none"
    oidc_issuer: str = ""  # the `iss` in tokens, e.g. http://localhost:8080/realms/teacher
    oidc_client_id: str = ""  # the public (PKCE) client the frontend signs in with
    oidc_jwks_url: str = ""  # signing keys; defaults to the provider's path under the issuer
    # Where to read the email when access tokens don't carry it (Cognito, TECH_SPEC D41).
    oidc_userinfo_url: str = ""
    # Signing out, for providers whose discovery document has no end_session_endpoint
    # (Cognito's /logout); the browser adds client_id and logout_uri.
    oidc_logout_url: str = ""
    # Where the provider's sign-in pages live, when that's not what discovery names (Cognito
    # on its own domain, auth.<domain>, D46). The browser uses it for the OAuth endpoints.
    oidc_sign_in_url: str = ""
    cookie_secure: bool = False  # True when served over HTTPS (forced in prod)
    # The first admin (D38): an account that signs in with this email, once verified.
    admin_email: str = ""
    # Where people reach whoever runs the app, shown in messages like a locked account's.
    # Empty: ADMIN_EMAIL. Also an admin dashboard setting.
    support_email: str = ""
    app_url: str = "http://localhost:5173"  # for links in emails

    # --- the legal documents' details (TECH_SPEC D67; app/legal/texts) ---
    privacy_email: str = "privacy@example.com"
    legal_email: str = "legal@example.com"
    governing_law: str = "Tennessee"  # the US state whose law governs the terms

    # --- email (invites, verification): Mailpit in development, SES in production ---
    smtp_host: str = ""  # empty: emails are only logged
    smtp_port: int = 1025
    smtp_username: str = ""
    smtp_password: SecretStr | None = None
    smtp_starttls: bool = False
    email_from: str = "no-reply@localhost"
    payments: PaymentsName = "none"

    # --- personal information in what learners send (TECH_SPEC D62) ---
    personal_info_check: PersonalInfoCheckName = "patterns"  # emails, phone numbers, ...
    # Names, addresses and more, by Amazon Comprehend (AWS only: the API's role may call it).
    # Runs only for learners with the deep-check feature flag, which starts off.
    personal_info_deep_check: PersonalInfoDeepCheckName = "none"
    aws_region: str = ""  # AWS_REGION; set on AWS (terraform/app/ecs.tf), for Comprehend

    # --- limits (TECH_SPEC D27; review S1, S2). Dollars per UTC day ---
    anonymous_max_curricula: int = 2
    account_max_curricula: int = 20
    anonymous_daily_usd: float = 0.50
    account_daily_usd: float = 5.00
    daily_budget_usd: float = 20.00  # the whole app; past it every model call is refused
    # All anonymous learners together, per day: past it they're asked to make an account,
    # and accounts keep working (review S20).
    anonymous_budget_usd: float = 5.00
    new_learners_per_address_per_day: int = 5  # anonymous learners made; 0: no limit (S20)
    model_calls_in_flight: int = 1  # model-calling requests per learner at once
    writes_per_minute_per_ip: int = 30  # state-changing requests; 0 turns the limit off

    # --- retention (TECH_SPEC D20; review S8, B6) ---
    audit_retention_days: int = 14  # what's recorded is each learner's own setting (D27)
    security_retention_days: int = 365
    anonymous_retention_days: int = 90  # idle anonymous learners, with their maps
    activity_retention_days: int = 760  # minutes used per day (D70): two years to compare

    # --- engagement analytics (TECH_SPEC D70) ---
    analytics_time_zone: str = "America/Chicago"  # where a day starts and ends
    app_version: str = "dev"  # the deployed build (Terraform sets the image tag); "dev": none

    @property
    def is_prod(self) -> bool:
        return self.environment == "prod"

    @property
    def vault_key(self) -> str:
        if self.secrets_key is not None and self.secrets_key.get_secret_value():
            return self.secrets_key.get_secret_value()
        return "" if self.is_prod else _DEV_SECRETS_KEY

    @property
    def hosts(self) -> list[str]:
        return [h.strip() for h in self.allowed_hosts.split(",") if h.strip()]

    @property
    def contact_email(self) -> str:
        """Where people reach whoever runs the app: SUPPORT_EMAIL, else ADMIN_EMAIL, or empty."""
        return self.support_email.strip() or self.admin_email.strip()

    @field_validator("support_email")
    @classmethod
    def _an_email_or_nothing(cls, value: str) -> str:
        value = value.strip()
        if value and (value.count("@") != 1 or any(c.isspace() for c in value)):
            raise ValueError("an email address, or empty")
        return value

    @model_validator(mode="after")
    def _safe_in_prod(self) -> Self:
        if not self.is_prod:
            return self
        problems = [
            message
            for unsafe, message in (
                (self.auth_provider == "none", "AUTH_PROVIDER=none (no sign-in)"),
                (self.llm_provider == "fake", "LLM_PROVIDER=fake"),
                (not self.cookie_secure, "COOKIE_SECURE is off (cookies sent over HTTP)"),
                (self.writes_per_minute_per_ip <= 0, "WRITES_PER_MINUTE_PER_IP=0 (no limit)"),
                ("*" in self.hosts or not self.hosts, "ALLOWED_HOSTS allows any host"),
                (not self.vault_key, "SECRETS_KEY is unset"),
                (bool(self.smtp_host) and not self.smtp_starttls, "SMTP_STARTTLS is off"),
            )
            if unsafe
        ]
        problems += [f"{name} isn't https" for name in self._plain_http_urls()]
        if problems:
            raise ConfigError("Unsafe for ENVIRONMENT=prod: " + "; ".join(problems))
        return self

    def _plain_http_urls(self) -> list[str]:
        """Every address the app sends to or links to must be https in prod."""
        urls = {
            "APP_URL": self.app_url,
            "OIDC_ISSUER": self.oidc_issuer,
            "OIDC_JWKS_URL": self.oidc_jwks_url,
            "OIDC_USERINFO_URL": self.oidc_userinfo_url,
            "OIDC_LOGOUT_URL": self.oidc_logout_url,
            "OIDC_SIGN_IN_URL": self.oidc_sign_in_url,
            "OPENAI_BASE_URL": self.openai_base_url or "",
        }
        if self.llm_provider == "ollama":
            urls["OLLAMA_BASE_URL"] = self.ollama_base_url
        return [name for name, url in urls.items() if url and not url.startswith("https://")]


@lru_cache
def get_settings() -> Settings:
    return Settings()  # pyright: ignore[reportCallIssue]  (required fields come from the env)
