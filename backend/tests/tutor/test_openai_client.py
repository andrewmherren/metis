"""OpenAICompatibleLLM (OpenAI / Ollama) against a stubbed SDK client, no network."""

from types import SimpleNamespace

import httpx
import openai
import pytest

from app.llm import LLMError, LLMRefusalError
from app.llm.openai_client import OpenAICompatibleLLM
from app.tutor import Grade

GRADE = Grade(score=1.0, feedback="Great", misconceptions=[])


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


def message(parsed=GRADE, refusal=None):
    return SimpleNamespace(parsed=parsed, refusal=refusal)


def generate(llm):
    return llm.generate(
        system="sys", prompt="hello", output_type=Grade, model="qwen3", effort="high"
    )


def test_returns_parsed_output_and_sends_expected_request():
    llm, completions = make_llm(message())
    assert generate(llm) == GRADE

    sent = completions.kwargs
    assert sent["model"] == "qwen3"
    assert sent["messages"] == [
        {"role": "system", "content": "sys"},
        {"role": "user", "content": "hello"},
    ]
    assert sent["response_format"] is Grade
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
    try:
        Grade.model_validate({"score": "not a number"})
    except Exception as exc:  # noqa: BLE001 - capturing a real ValidationError to replay
        validation_error = exc
    llm, _ = make_llm(error=validation_error)
    with pytest.raises(LLMError, match="didn't match Grade"):
        generate(llm)


def test_sdk_errors_are_wrapped():
    error = openai.APIConnectionError(request=httpx.Request("POST", "http://ollama"))
    llm, _ = make_llm(error=error)
    with pytest.raises(LLMError, match="request failed") as excinfo:
        generate(llm)
    assert excinfo.value.__cause__ is error
