from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel

from app.llm.streaming import consume_json_stream


@dataclass
class Call:
    system: str
    prompt: str
    output_type: type
    model: str
    effort: str


@dataclass
class FakeLLM:
    """Returns queued responses in order and records every call.

    `generate_streaming` streams the queued response's JSON a few characters at a time, so
    partial-object handling is exercised the way a real model's tokens would.
    """

    responses: list[BaseModel] = field(default_factory=list)
    calls: list[Call] = field(default_factory=list)
    partials: list[dict] = field(default_factory=list)

    def generate(self, *, system, prompt, output_type, model, effort, on_usage=None) -> Any:
        self.calls.append(Call(system, prompt, output_type, model, effort))
        response = self.responses.pop(0)
        assert isinstance(response, output_type), f"expected {output_type}, queued {response}"
        return response

    def generate_streaming(
        self, *, system, prompt, output_type, model, effort, on_partial, on_usage=None
    ):
        response = self.generate(
            system=system, prompt=prompt, output_type=output_type, model=model, effort=effort
        )
        text = response.model_dump_json()

        def record(partial):
            self.partials.append(partial)
            on_partial(partial)

        chunks = (text[i : i + 7] for i in range(0, len(text), 7))
        return consume_json_stream(chunks, output_type, record)
