import pytest

from app.config import ConfigError, Settings
from app.llm.anthropic_client import AnthropicLLM
from app.llm.factory import build_llm, tier_models
from app.llm.openai_client import OpenAICompatibleLLM
from app.llm.profiles import TierModels


def settings(**overrides) -> Settings:
    # Explicit values for every LLM field so the container's real .env can't leak into tests.
    base = {
        "app_name": "Test",
        "llm_provider": "anthropic",
        "smart_model": None,
        "fast_model": None,
        "anthropic_api_key": None,
        "openai_api_key": None,
        "openai_base_url": None,
        "ollama_base_url": "http://ollama-host:11434/v1",
    }
    return Settings(**(base | overrides))


def test_anthropic_provider():
    llm = build_llm(settings(anthropic_api_key="sk-ant-test"))
    assert isinstance(llm, AnthropicLLM)


def test_openai_provider_uses_custom_base_url():
    llm = build_llm(
        settings(llm_provider="openai", openai_api_key="sk-test", openai_base_url="http://x/v1")
    )
    assert isinstance(llm, OpenAICompatibleLLM)
    assert str(llm._client.base_url) == "http://x/v1/"


def test_ollama_provider_needs_no_key():
    llm = build_llm(settings(llm_provider="ollama"))
    assert isinstance(llm, OpenAICompatibleLLM)
    assert str(llm._client.base_url) == "http://ollama-host:11434/v1/"


@pytest.mark.parametrize(
    ("provider", "env_name"),
    [("anthropic", "ANTHROPIC_API_KEY"), ("openai", "OPENAI_API_KEY")],
)
def test_missing_or_blank_keys_are_reported_by_name(provider, env_name):
    for key in (None, "  "):
        field = f"{provider}_api_key"
        with pytest.raises(ConfigError, match=env_name):
            build_llm(settings(llm_provider=provider, **{field: key}))


def test_anthropic_has_default_models():
    assert tier_models(settings()) == TierModels("claude-opus-5-5", "claude-haiku-5-5")
    assert tier_models(settings(smart_model="a", fast_model="b")) == TierModels("a", "b")


def test_fast_falls_back_to_smart_without_a_provider_default():
    assert tier_models(settings(llm_provider="ollama", smart_model="qwen3")) == TierModels(
        "qwen3", "qwen3"
    )


@pytest.mark.parametrize("provider", ["openai", "ollama"])
def test_providers_without_defaults_require_smart_model(provider):
    with pytest.raises(ConfigError, match="SMART_MODEL"):
        tier_models(settings(llm_provider=provider))
