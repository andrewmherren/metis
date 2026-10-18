"""Builds the configured `StructuredLLM`. The only place that knows which providers exist.

Adding a connector: implement `StructuredLLM` in a new module, add it to `LLMProvider` in
config.py, and add a branch here.
"""

from app.config import ConfigError, Settings
from app.llm.anthropic_client import AnthropicLLM
from app.llm.client import StructuredLLM
from app.llm.openai_client import OpenAICompatibleLLM
from app.llm.profiles import TierModels

# Providers with obvious default models (smart, fast). Others (OpenAI, Ollama) must name one
# explicitly, since the right choice depends on the account or on which models were pulled.
_DEFAULT_MODELS = {"anthropic": TierModels(smart="claude-opus-5-5", fast="claude-haiku-5-5")}


def build_llm(settings: Settings) -> StructuredLLM:
    match settings.llm_provider:
        case "anthropic":
            key = _require(settings.anthropic_api_key, "ANTHROPIC_API_KEY")
            return AnthropicLLM(api_key=key)
        case "openai":
            key = _require(settings.openai_api_key, "OPENAI_API_KEY")
            return OpenAICompatibleLLM(
                api_key=key,
                base_url=settings.openai_base_url,
                send_reasoning_effort=settings.openai_reasoning_effort,
            )
        case "ollama":
            return OpenAICompatibleLLM(
                api_key="ollama",  # Ollama ignores the key, but the SDK requires one
                base_url=settings.ollama_base_url,
                send_reasoning_effort=settings.openai_reasoning_effort,
            )
        case "fake":
            raise ConfigError("The fake provider is built by app.tutor.factory.build_tutors")


def tier_models(settings: Settings) -> TierModels:
    """The smart and fast models for the configured provider (TECH_SPEC D32)."""
    default = _DEFAULT_MODELS.get(settings.llm_provider)
    smart = settings.smart_model or (default.smart if default else None)
    if smart is None:
        raise ConfigError(f"Set SMART_MODEL in .env (required for {settings.llm_provider})")
    fast = settings.fast_model or (default.fast if default else smart)
    return TierModels(smart=smart, fast=fast)


def _require(secret, env_name: str) -> str:
    if secret is None or not secret.get_secret_value().strip():
        raise ConfigError(f"Set {env_name} in .env")
    return secret.get_secret_value()
