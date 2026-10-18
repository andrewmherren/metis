"""Secrets an admin enters in the dashboard, such as the model's API key (TECH_SPEC D42).

They're stored encrypted in `app_secrets` (Fernet: AES-128-CBC with an HMAC), under a key
derived from `SECRETS_KEY`, which lives outside the database: in `.env` locally, in SSM
Parameter Store on AWS. A copy of the database alone doesn't reveal them. The dashboard
never shows one again; it shows its last four characters.
"""

import base64
import hashlib
from dataclasses import dataclass

from cryptography.fernet import Fernet, InvalidToken

from app.config import ConfigError


@dataclass(frozen=True, slots=True)
class SecretSpec:
    name: str  # the Settings field it overrides
    label: str
    help: str


SECRETS: tuple[SecretSpec, ...] = (
    SecretSpec(
        "anthropic_api_key",
        "Anthropic API key",
        "From console.anthropic.com > API keys. Used when the provider is anthropic.",
    ),
    SecretSpec(
        "openai_api_key",
        "OpenAI API key",
        "From platform.openai.com > API keys. Used when the provider is openai.",
    ),
)
SECRET_NAMES = frozenset(spec.name for spec in SECRETS)
MIN_LENGTH, MAX_LENGTH = 20, 500


class Vault:
    """Encrypts and decrypts secret values with a key derived from SECRETS_KEY."""

    def __init__(self, secrets_key: str) -> None:
        if not secrets_key:
            raise ConfigError("Set SECRETS_KEY to store secrets from the dashboard")
        # Any string works as SECRETS_KEY: Fernet needs 32 bytes, so derive them.
        digest = hashlib.sha256(secrets_key.encode()).digest()
        self._fernet = Fernet(base64.urlsafe_b64encode(digest))

    def encrypt(self, value: str) -> str:
        return self._fernet.encrypt(value.encode()).decode()

    def decrypt(self, token: str) -> str | None:
        """None if it was encrypted under another key (SECRETS_KEY changed)."""
        try:
            return self._fernet.decrypt(token.encode()).decode()
        except InvalidToken:
            return None


def checked(name: str, value: str) -> str:
    """The value to store, or ConfigError if it can't be a key."""
    if name not in SECRET_NAMES:
        raise ConfigError(f"Not a secret the dashboard stores: {name}")
    value = value.strip()
    if not MIN_LENGTH <= len(value) <= MAX_LENGTH or any(c.isspace() for c in value):
        raise ConfigError("That doesn't look like an API key")
    return value


def hint(value: str) -> str:
    """What the dashboard shows of a stored secret."""
    return "…" + value[-4:]
