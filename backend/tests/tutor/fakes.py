from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel


@dataclass
class Call:
    system: str
    prompt: str
    output_type: type
    model: str
    effort: str


@dataclass
class FakeLLM:
    """Returns queued responses in order and records every call."""

    responses: list[BaseModel] = field(default_factory=list)
    calls: list[Call] = field(default_factory=list)

    def generate(self, *, system, prompt, output_type, model, effort) -> Any:
        self.calls.append(Call(system, prompt, output_type, model, effort))
        response = self.responses.pop(0)
        assert isinstance(response, output_type), f"expected {output_type}, queued {response}"
        return response
