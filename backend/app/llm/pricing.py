"""What model calls cost, for metering and spend caps (review S1, A5).

Prices are US dollars per million tokens. **Check them against the provider's pricing page
whenever a model changes**; the usage report and the daily caps are only as right as this
table. A model that isn't listed is charged at the dearest known rate, so a new model can't
slip under a cap unnoticed. Last checked 2026-10-25, against
https://platform.claude.com/docs/en/about-claude/pricing (standard, global routing).

Cache reads and writes are counted as input (`usage_of`), at the full input price: a little
dear, which errs on the side of the caps.
"""

from dataclasses import dataclass

from app.llm.client import Usage


@dataclass(frozen=True, slots=True)
class Price:
    input: float  # per million input tokens
    output: float  # per million output tokens
    long: Price | None = None  # instead, for a prompt over LONG_PROMPT tokens (Haiku 5.5)


LONG_PROMPT = 100_000

PRICES: dict[str, Price] = {
    "claude-opus-5-5": Price(4.00, 20.00),  # the default smart model
    "claude-sonnet-5-5": Price(2.00, 10.00),
    "claude-haiku-5-5": Price(0.10, 0.50, long=Price(0.50, 2.50)),  # the default fast model
    # Not defaults, but an admin can name them in the dashboard:
    "claude-opus-5": Price(5.00, 25.00),
    "claude-fable-5-1": Price(10.00, 50.00),
}
WEB_SEARCH = 0.01  # per search (Claude's web search tool: $10 per 1,000)
FALLBACK = max(PRICES.values(), key=lambda p: p.output)
FREE_PROVIDERS = frozenset({"fake", "ollama"})  # canned, or on Drew's own machine


def cost(provider: str, model: str, usage: Usage) -> float:
    if provider in FREE_PROVIDERS:
        return 0.0
    price = PRICES.get(model, FALLBACK)
    if price.long is not None and usage.input_tokens > LONG_PROMPT:
        price = price.long
    tokens = usage.input_tokens * price.input + usage.output_tokens * price.output
    return tokens / 1_000_000 + usage.web_searches * WEB_SEARCH
