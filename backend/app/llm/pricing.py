"""What model calls cost, for metering and spend caps (review S1, A5).

Prices are US dollars per million tokens. **Check them against the provider's pricing page
whenever a model changes**; the usage report and the daily caps are only as right as this
table. A model that isn't listed is charged at the dearest known rate, so a new model can't
slip under a cap unnoticed.
"""

from dataclasses import dataclass

from app.llm.client import Usage


@dataclass(frozen=True, slots=True)
class Price:
    input: float  # per million input tokens
    output: float  # per million output tokens


PRICES: dict[str, Price] = {
    "claude-opus-5-5": Price(5.00, 25.00),
    "claude-sonnet-5-5": Price(3.00, 15.00),
    "claude-haiku-5-5": Price(1.00, 5.00),
}
WEB_SEARCH = 0.01  # per search (Claude's web search tool: $10 per 1,000)
FALLBACK = max(PRICES.values(), key=lambda p: p.output)
FREE_PROVIDERS = frozenset({"fake", "ollama"})  # canned, or on Drew's own machine


def cost(provider: str, model: str, usage: Usage) -> float:
    if provider in FREE_PROVIDERS:
        return 0.0
    price = PRICES.get(model, FALLBACK)
    tokens = usage.input_tokens * price.input + usage.output_tokens * price.output
    return tokens / 1_000_000 + usage.web_searches * WEB_SEARCH
