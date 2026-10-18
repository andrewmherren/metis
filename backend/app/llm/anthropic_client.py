"""Claude implementation of `StructuredLLM`, using the official SDK's structured outputs."""

from collections.abc import Iterator

import anthropic

from app.llm.client import (
    Effort,
    LLMError,
    LLMRefusalError,
    PartialCallback,
    T,
    Usage,
    UsageCallback,
)
from app.llm.streaming import consume_json_stream

# On a safety decline, the API re-runs the request on a suitable fallback model in the same call.
_FALLBACK_BETA = "server-side-fallback-2026-07-01"
_MAX_TOKENS = 16000
# The SDK's defaults (10 minutes, 2 retries) would let a stuck call hold a server worker for
# half an hour (review S2). These are overridden from settings by the factory.
DEFAULT_TIMEOUT = 120.0
DEFAULT_RETRIES = 1


class AnthropicLLM:
    def __init__(
        self,
        api_key: str | None = None,
        client: anthropic.Anthropic | None = None,
        timeout: float = DEFAULT_TIMEOUT,
        max_retries: int = DEFAULT_RETRIES,
    ):
        self._client = client or anthropic.Anthropic(
            api_key=api_key, timeout=timeout, max_retries=max_retries
        )

    def _request(self, system: str, prompt: str, output_type: type, model: str, effort: Effort):
        return {
            "model": model,
            "max_tokens": _MAX_TOKENS,
            "system": system,
            "messages": [{"role": "user", "content": prompt}],
            "output_format": output_type,
            "output_config": {"effort": effort},
            "betas": [_FALLBACK_BETA],
            "fallbacks": "default",
        }

    def generate(
        self,
        *,
        system: str,
        prompt: str,
        output_type: type[T],
        model: str,
        effort: Effort,
        on_usage: UsageCallback | None = None,
    ) -> T:
        try:
            response = self._client.beta.messages.parse(
                **self._request(system, prompt, output_type, model, effort)
            )
        except anthropic.APIError as exc:
            raise LLMError(f"Claude request failed: {exc}") from exc
        _report(getattr(response, "usage", None), on_usage)
        _check_stop_reason(response.stop_reason)
        if response.parsed_output is None:
            raise LLMError("Claude returned no structured output")
        return response.parsed_output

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
        def chunks() -> Iterator[str]:
            with self._client.beta.messages.stream(
                **self._request(system, prompt, output_type, model, effort)
            ) as stream:
                yield from stream.text_stream
                final = stream.get_final_message()
                _report(getattr(final, "usage", None), on_usage)
                _check_stop_reason(final.stop_reason)

        try:
            return consume_json_stream(chunks(), output_type, on_partial)
        except anthropic.APIError as exc:
            raise LLMError(f"Claude request failed: {exc}") from exc


def usage_of(usage) -> Usage:
    """The SDK's usage object as ours; cache reads and writes count as input."""
    if usage is None:
        return Usage()
    tools = getattr(usage, "server_tool_use", None)
    return Usage(
        input_tokens=(usage.input_tokens or 0)
        + (getattr(usage, "cache_creation_input_tokens", 0) or 0)
        + (getattr(usage, "cache_read_input_tokens", 0) or 0),
        output_tokens=usage.output_tokens or 0,
        web_searches=(getattr(tools, "web_search_requests", 0) or 0) if tools else 0,
    )


def _report(usage, on_usage: UsageCallback | None) -> None:
    if on_usage is not None:
        on_usage(usage_of(usage))


def _check_stop_reason(stop_reason: str | None) -> None:
    if stop_reason == "refusal":
        raise LLMRefusalError("Claude declined this request")
    if stop_reason == "max_tokens":
        raise LLMError(f"Response hit the {_MAX_TOKENS}-token limit and was cut off")
