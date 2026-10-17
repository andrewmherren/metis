"""Shared helper for streamed structured output: incremental partial-JSON parsing."""

from collections.abc import Iterable

import pydantic
import pydantic_core

from app.llm.client import LLMError, PartialCallback, T


def consume_json_stream(
    chunks: Iterable[str], output_type: type[T], on_partial: PartialCallback
) -> T:
    """Accumulate streamed JSON text, report partial objects, and validate the whole at the end.

    Partial parsing runs only when a chunk closes a JSON value (`}` or `]`), which is when
    something new can have completed; that keeps it cheap on long outputs.
    """
    text = ""
    for chunk in chunks:
        text += chunk
        if "}" in chunk or "]" in chunk:
            partial = pydantic_core.from_json(text, allow_partial=True)
            if isinstance(partial, dict):
                on_partial(partial)
    try:
        return output_type.model_validate_json(text)
    except pydantic.ValidationError as exc:
        raise LLMError(f"Streamed output didn't match {output_type.__name__}: {exc}") from exc
