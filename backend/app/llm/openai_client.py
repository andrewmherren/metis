"""OpenAI-compatible implementation of `StructuredLLM`: OpenAI itself, Ollama, or any other
server that speaks the Chat Completions API with `response_format` structured outputs."""

import openai
import pydantic

from app.llm.client import Effort, LLMError, LLMRefusalError, T


class OpenAICompatibleLLM:
    def __init__(
        self,
        *,
        api_key: str,
        base_url: str | None = None,
        send_reasoning_effort: bool = False,
        client: openai.OpenAI | None = None,
    ) -> None:
        self._client = client or openai.OpenAI(api_key=api_key, base_url=base_url)
        # Only reasoning models accept `reasoning_effort`; others reject the request outright.
        self._send_reasoning_effort = send_reasoning_effort

    def generate(
        self,
        *,
        system: str,
        prompt: str,
        output_type: type[T],
        model: str,
        effort: Effort,
    ) -> T:
        extra = {"reasoning_effort": effort} if self._send_reasoning_effort else {}
        try:
            completion = self._client.chat.completions.parse(
                model=model,
                messages=[
                    {"role": "system", "content": system},
                    {"role": "user", "content": prompt},
                ],
                response_format=output_type,
                **extra,
            )
        except openai.LengthFinishReasonError as exc:
            raise LLMError("Response hit the token limit and was cut off") from exc
        except openai.ContentFilterFinishReasonError as exc:
            raise LLMRefusalError("The model's content filter blocked this request") from exc
        except pydantic.ValidationError as exc:
            # Common with small local models: JSON that doesn't match the schema.
            raise LLMError(f"Model output didn't match {output_type.__name__}: {exc}") from exc
        except openai.APIError as exc:
            raise LLMError(f"Model request failed: {exc}") from exc

        message = completion.choices[0].message
        if message.refusal:
            raise LLMRefusalError(f"The model declined: {message.refusal}")
        if message.parsed is None:
            raise LLMError("The model returned no structured output")
        return message.parsed
