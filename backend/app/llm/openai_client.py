"""OpenAI-compatible implementation of `StructuredLLM`: OpenAI itself, Ollama, or any other
server that speaks the Chat Completions API with `response_format` structured outputs."""

from collections.abc import Iterator
from contextlib import contextmanager

import openai
import pydantic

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


class OpenAICompatibleLLM:
    def __init__(
        self,
        *,
        api_key: str,
        base_url: str | None = None,
        send_reasoning_effort: bool = False,
        client: openai.OpenAI | None = None,
        timeout: float = 120.0,  # explicit, like AnthropicLLM (review S2)
        max_retries: int = 1,
    ) -> None:
        self._client = client or openai.OpenAI(
            api_key=api_key, base_url=base_url, timeout=timeout, max_retries=max_retries
        )
        # Only reasoning models accept `reasoning_effort`; others reject the request outright.
        self._send_reasoning_effort = send_reasoning_effort

    def _request(self, system: str, prompt: str, output_type: type, model: str, effort: Effort):
        request = {
            "model": model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": prompt},
            ],
            "response_format": output_type,
        }
        if self._send_reasoning_effort:
            request["reasoning_effort"] = effort
        return request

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
        with _translate_errors(output_type):
            completion = self._client.chat.completions.parse(
                **self._request(system, prompt, output_type, model, effort)
            )
        _report(getattr(completion, "usage", None), on_usage)
        return _parsed(completion.choices[0].message)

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
            with self._client.chat.completions.stream(
                **self._request(system, prompt, output_type, model, effort),
                stream_options={"include_usage": True},
            ) as stream:
                for event in stream:
                    if event.type == "content.delta":
                        yield event.delta
                final = stream.get_final_completion()
                _report(getattr(final, "usage", None), on_usage)
                message = final.choices[0].message
                if message.refusal:
                    raise LLMRefusalError(f"The model declined: {message.refusal}")

        with _translate_errors(output_type):
            return consume_json_stream(chunks(), output_type, on_partial)


@contextmanager
def _translate_errors(output_type: type):
    try:
        yield
    except openai.LengthFinishReasonError as exc:
        raise LLMError("Response hit the token limit and was cut off") from exc
    except openai.ContentFilterFinishReasonError as exc:
        raise LLMRefusalError("The model's content filter blocked this request") from exc
    except pydantic.ValidationError as exc:
        # Common with small local models: JSON that doesn't match the schema.
        raise LLMError(f"Model output didn't match {output_type.__name__}: {exc}") from exc
    except openai.APIError as exc:
        raise LLMError(f"Model request failed: {exc}") from exc


def _report(usage, on_usage: UsageCallback | None) -> None:
    if on_usage is not None and usage is not None:
        on_usage(Usage(usage.prompt_tokens or 0, usage.completion_tokens or 0))


def _parsed(message):
    if message.refusal:
        raise LLMRefusalError(f"The model declined: {message.refusal}")
    if message.parsed is None:
        raise LLMError("The model returned no structured output")
    return message.parsed
