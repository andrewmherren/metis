"""AnthropicLLM against a stubbed SDK client: request shape and response handling, no network."""

# Test doubles stand in for the SDK client (SimpleNamespace, captured request kwargs), which
# the SDK's own types can't describe; the adapter's behaviour is what these tests check.
# pyright: reportArgumentType=false, reportOptionalSubscript=false, reportOperatorIssue=false

from types import SimpleNamespace

import anthropic
import httpx
import pytest

from app.llm import LLMError, LLMRefusalError
from app.llm.anthropic_client import AnthropicLLM
from app.tutor.schemas import CheckQuestion

RESULT = CheckQuestion(question="Why?")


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
        system="sys",
        prompt="hello",
        output_type=CheckQuestion,
        model="claude-opus-5-5",
        effort="low",
    )


def test_returns_parsed_output_and_sends_expected_request():
    llm, messages = make_llm(SimpleNamespace(stop_reason="end_turn", parsed_output=RESULT))
    assert generate(llm) == RESULT

    sent = messages.kwargs
    assert sent["model"] == "claude-opus-5-5"
    assert sent["system"] == "sys"
    assert sent["messages"] == [{"role": "user", "content": "hello"}]
    assert sent["output_format"] is CheckQuestion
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


class StubStream:
    def __init__(self, chunks, stop_reason="end_turn"):
        self.text_stream = iter(chunks)
        self._stop_reason = stop_reason

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def get_final_message(self):
        return SimpleNamespace(stop_reason=self._stop_reason)


def make_streaming_llm(chunks, stop_reason="end_turn"):
    messages = SimpleNamespace(stream=lambda **kwargs: StubStream(chunks, stop_reason))
    return AnthropicLLM(client=SimpleNamespace(beta=SimpleNamespace(messages=messages)))


def stream(llm, partials):
    return llm.generate_streaming(
        system="s",
        prompt="p",
        output_type=CheckQuestion,
        model="m",
        effort="low",
        on_partial=partials.append,
    )


def test_streaming_reports_partials_and_returns_the_validated_object():
    partials = []
    llm = make_streaming_llm(['{"quest', 'ion": "Wh', 'y?"}'])
    assert stream(llm, partials) == CheckQuestion(question="Why?")
    assert partials == [{"question": "Why?"}]


def test_streaming_refusal_raises():
    llm = make_streaming_llm(['{"question": ""}'], stop_reason="refusal")
    with pytest.raises(LLMRefusalError):
        stream(llm, [])


def test_streaming_invalid_json_raises():
    with pytest.raises(LLMError, match="didn't match"):
        stream(make_streaming_llm(['{"nope": 1}']), [])
