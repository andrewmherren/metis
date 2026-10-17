"""The one interface every model call goes through.

The app only ever needs "send a system + user prompt, get back a validated Pydantic object",
so that is the whole interface. Swapping providers (or adding a fake for tests) means
implementing one method.
"""

from typing import Literal, Protocol, TypeVar

from pydantic import BaseModel

T = TypeVar("T", bound=BaseModel)

# How hard the model should think: cheaper and faster at "low", more thorough at "high".
Effort = Literal["low", "medium", "high"]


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
