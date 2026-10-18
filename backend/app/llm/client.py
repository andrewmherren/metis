"""The one interface every model call goes through.

The app only ever needs "send a system + user prompt, get back a validated Pydantic object",
optionally watching the object grow while it streams. Swapping providers (or adding a fake
for tests) means implementing these two methods.
"""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Literal, Protocol, TypeVar

from pydantic import BaseModel

T = TypeVar("T", bound=BaseModel)

# How hard the model should think: cheaper and faster at "low", more thorough at "high".
Effort = Literal["low", "medium", "high"]

# Receives the partially generated object (parsed from incomplete JSON) as it grows.
PartialCallback = Callable[[dict[str, Any]], None]


@dataclass(frozen=True, slots=True)
class Usage:
    """What one call consumed, for metering and cost (review S1)."""

    input_tokens: int = 0
    output_tokens: int = 0
    web_searches: int = 0

    def __add__(self, other: "Usage") -> "Usage":
        return Usage(
            self.input_tokens + other.input_tokens,
            self.output_tokens + other.output_tokens,
            self.web_searches + other.web_searches,
        )


# Receives the call's usage once it's known (also after a failure, when the provider says).
UsageCallback = Callable[[Usage], None]


class LLMError(RuntimeError):
    """The model call failed or returned something unusable."""


class LLMRefusalError(LLMError):
    """The model declined the request (e.g. a safety classifier fired)."""


class StructuredLLM(Protocol):
    def generate(
        self,
        *,
        system: str,
        prompt: str,
        output_type: type[T],
        model: str,
        effort: Effort,
        on_usage: UsageCallback | None = None,
    ) -> T: ...

    def generate_streaming(
        self,
        *,
        system: str,
        prompt: str,
        output_type: type[T],
        model: str,
        effort: Effort,
        on_partial: PartialCallback,
        on_usage: UsageCallback | None = None,
    ) -> T:
        """Like `generate`, calling `on_partial` with the partial object as it streams."""
        ...
