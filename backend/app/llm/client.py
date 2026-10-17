"""The one interface every model call goes through.

The app only ever needs "send a system + user prompt, get back a validated Pydantic object",
optionally watching the object grow while it streams. Swapping providers (or adding a fake
for tests) means implementing these two methods.
"""

from collections.abc import Callable
from typing import Any, Literal, Protocol, TypeVar

from pydantic import BaseModel

T = TypeVar("T", bound=BaseModel)

# How hard the model should think: cheaper and faster at "low", more thorough at "high".
Effort = Literal["low", "medium", "high"]

# Receives the partially generated object (parsed from incomplete JSON) as it grows.
PartialCallback = Callable[[dict[str, Any]], None]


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
    ) -> T:
        """Like `generate`, calling `on_partial` with the partial object as it streams."""
        ...
