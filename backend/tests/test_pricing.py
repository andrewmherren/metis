"""What model calls cost (review S1): the spend caps and the usage report rest on it."""

from pytest import approx

from app.llm.client import Usage
from app.llm.pricing import FALLBACK, LONG_PROMPT, PRICES, cost


def test_a_call_costs_its_tokens_at_the_models_price():
    used = Usage(input_tokens=50_000, output_tokens=100_000)
    assert cost("anthropic", "claude-opus-5-5", used) == approx(0.20 + 2.00)
    assert cost("anthropic", "claude-haiku-5-5", used) == approx(0.005 + 0.05)


def test_haiku_costs_more_for_a_long_prompt():
    short = Usage(input_tokens=LONG_PROMPT, output_tokens=0)
    long = Usage(input_tokens=LONG_PROMPT + 1, output_tokens=0)
    assert cost("anthropic", "claude-haiku-5-5", short) == approx(LONG_PROMPT * 0.10 / 1e6)
    assert cost("anthropic", "claude-haiku-5-5", long) == approx((LONG_PROMPT + 1) * 0.50 / 1e6)


def test_an_unknown_model_is_charged_the_dearest_rate():
    assert max(PRICES.values(), key=lambda p: p.output) == FALLBACK
    used = Usage(output_tokens=1_000_000)
    assert cost("anthropic", "claude-new-model", used) == FALLBACK.output


def test_searches_cost_a_cent_and_local_models_nothing():
    assert cost("anthropic", "claude-opus-5-5", Usage(web_searches=3)) == approx(0.03)
    assert cost("ollama", "gpt-oss:20b", Usage(input_tokens=10**6, output_tokens=10**6)) == 0.0
