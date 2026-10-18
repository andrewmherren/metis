"""OpenAICompatibleLLM (OpenAI / Ollama) against a stubbed SDK client, no network."""

# Test doubles stand in for the SDK client (SimpleNamespace, captured request kwargs), which
# the SDK's own types can't describe; the adapter's behaviour is what these tests check.
# pyright: reportArgumentType=false, reportOptionalSubscript=false, reportOperatorIssue=false

from types import SimpleNamespace

import httpx
import openai
import pytest
from pydantic import ValidationError

from app.llm import LLMError, LLMRefusalError
from app.llm.openai_client import OpenAICompatibleLLM
from app.tutor.schemas import CheckQuestion

RESULT = CheckQuestion(question="Why?")


class StubCompletions:
    def __init__(self, message=None, error=None):
        self.message, self.error, self.kwargs = message, error, None

    def parse(self, **kwargs):
        self.kwargs = kwargs
        if self.error:
            raise self.error
        return SimpleNamespace(choices=[SimpleNamespace(message=self.message)])


def make_llm(message=None, error=None, send_reasoning_effort=False):
    completions = StubCompletions(message, error)
    client = SimpleNamespace(chat=SimpleNamespace(completions=completions))
    llm = OpenAICompatibleLLM(
        api_key="unused", client=client, send_reasoning_effort=send_reasoning_effort
    )
    return llm, completions


def message(parsed=RESULT, refusal=None):
    return SimpleNamespace(parsed=parsed, refusal=refusal)


def generate(llm):
    return llm.generate(
        system="sys", prompt="hello", output_type=CheckQuestion, model="qwen3", effort="high"
    )


def test_returns_parsed_output_and_sends_expected_request():
    llm, completions = make_llm(message())
    assert generate(llm) == RESULT

    sent = completions.kwargs
    assert sent["model"] == "qwen3"
    assert sent["messages"] == [
        {"role": "system", "content": "sys"},
        {"role": "user", "content": "hello"},
    ]
    assert sent["response_format"] is CheckQuestion
    assert "reasoning_effort" not in sent


def test_reasoning_effort_is_sent_only_when_enabled():
    llm, completions = make_llm(message(), send_reasoning_effort=True)
    generate(llm)
    assert completions.kwargs["reasoning_effort"] == "high"


def test_refusal_raises_refusal_error():
    llm, _ = make_llm(message(parsed=None, refusal="I can't help with that"))
    with pytest.raises(LLMRefusalError, match="can't help"):
        generate(llm)


def test_missing_parsed_output_raises():
    llm, _ = make_llm(message(parsed=None))
    with pytest.raises(LLMError, match="no structured output"):
        generate(llm)


def test_schema_mismatch_from_a_small_model_is_wrapped():
    with pytest.raises(ValidationError) as caught:  # a real ValidationError to replay
        CheckQuestion.model_validate({"question": 5})
    llm, _ = make_llm(error=caught.value)
    with pytest.raises(LLMError, match="didn't match CheckQuestion"):
        generate(llm)


def test_sdk_errors_are_wrapped():
    error = openai.APIConnectionError(request=httpx.Request("POST", "http://ollama"))
    llm, _ = make_llm(error=error)
    with pytest.raises(LLMError, match="request failed") as excinfo:
        generate(llm)
    assert excinfo.value.__cause__ is error


class StubChatStream:
    def __init__(self, chunks, refusal=None):
        self._events = [SimpleNamespace(type="content.delta", delta=c) for c in chunks]
        self._refusal = refusal

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def __iter__(self):
        return iter(self._events)

    def get_final_completion(self):
        message = SimpleNamespace(refusal=self._refusal)
        return SimpleNamespace(choices=[SimpleNamespace(message=message)])


def make_streaming(chunks, refusal=None):
    completions = SimpleNamespace(stream=lambda **kwargs: StubChatStream(chunks, refusal))
    client = SimpleNamespace(chat=SimpleNamespace(completions=completions))
    return OpenAICompatibleLLM(api_key="unused", client=client)


def stream(llm):
    return llm.generate_streaming(
        system="s",
        prompt="p",
        output_type=CheckQuestion,
        model="m",
        effort="low",
        on_partial=lambda partial: None,
    )


def test_streaming_returns_the_validated_object():
    assert stream(make_streaming(['{"question"', ': "Why?"}'])) == CheckQuestion(question="Why?")


def test_streaming_refusal_raises():
    with pytest.raises(LLMRefusalError, match="declined"):
        stream(make_streaming(['{"question": ""}'], refusal="no"))
