"""AnthropicLLM against a stubbed SDK client: request shape and response handling, no network."""

from types import SimpleNamespace

import anthropic
import httpx
import pytest

from app.llm import LLMError, LLMRefusalError
from app.llm.anthropic_client import AnthropicLLM
from app.tutor import Grade

GRADE = Grade(score=1.0, feedback="Great", misconceptions=[])


class StubMessages:
    def __init__(self, response=None, error=None):
        self.response, self.error, self.kwargs = response, error, None

    def parse(self, **kwargs):
        self.kwargs = kwargs
        if self.error:
            raise self.error
        return self.response


def make_llm(response=None, error=None):
    messages = StubMessages(response, error)
    client = SimpleNamespace(beta=SimpleNamespace(messages=messages))
    return AnthropicLLM(client=client), messages


def generate(llm):
    return llm.generate(
        system="sys", prompt="hello", output_type=Grade, model="claude-opus-5-5", effort="low"
    )


def test_returns_parsed_output_and_sends_expected_request():
    llm, messages = make_llm(SimpleNamespace(stop_reason="end_turn", parsed_output=GRADE))
    assert generate(llm) == GRADE

    sent = messages.kwargs
    assert sent["model"] == "claude-opus-5-5"
    assert sent["system"] == "sys"
    assert sent["messages"] == [{"role": "user", "content": "hello"}]
    assert sent["output_format"] is Grade
    assert sent["output_config"] == {"effort": "low"}
    assert sent["fallbacks"] == "default"


def test_refusal_raises_refusal_error():
    llm, _ = make_llm(SimpleNamespace(stop_reason="refusal", parsed_output=None))
    with pytest.raises(LLMRefusalError):
        generate(llm)


def test_truncated_output_raises():
    llm, _ = make_llm(SimpleNamespace(stop_reason="max_tokens", parsed_output=None))
    with pytest.raises(LLMError, match="cut off"):
        generate(llm)


def test_sdk_errors_are_wrapped():
    error = anthropic.APIConnectionError(request=httpx.Request("POST", "https://x"))
    llm, _ = make_llm(error=error)
    with pytest.raises(LLMError, match="request failed") as excinfo:
        generate(llm)
    assert excinfo.value.__cause__ is error
