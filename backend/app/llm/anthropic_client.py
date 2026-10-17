"""Claude implementation of `StructuredLLM`, using the official SDK's structured outputs."""

import anthropic

from app.llm.client import Effort, LLMError, LLMRefusalError, T

# On a safety decline, the API re-runs the request on a suitable fallback model in the same call.
_FALLBACK_BETA = "server-side-fallback-2026-07-01"
_MAX_TOKENS = 16000


class AnthropicLLM:
    def __init__(self, api_key: str | None = None, client: anthropic.Anthropic | None = None):
        self._client = client or anthropic.Anthropic(api_key=api_key)

    def generate(
        self,
        *,
        system: str,
        prompt: str,
        output_type: type[T],
        model: str,
        effort: Effort,
    ) -> T:
        try:
            response = self._client.beta.messages.parse(
                model=model,
                max_tokens=_MAX_TOKENS,
                system=system,
                messages=[{"role": "user", "content": prompt}],
                output_format=output_type,
                output_config={"effort": effort},
                betas=[_FALLBACK_BETA],
                fallbacks="default",
            )
        except anthropic.APIError as exc:
            raise LLMError(f"Claude request failed: {exc}") from exc

        if response.stop_reason == "refusal":
            raise LLMRefusalError("Claude declined this request")
        if response.stop_reason == "max_tokens":
            raise LLMError(f"Response hit the {_MAX_TOKENS}-token limit and was cut off")
        if response.parsed_output is None:
            raise LLMError("Claude returned no structured output")
        return response.parsed_output
