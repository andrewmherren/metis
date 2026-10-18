"""Shared vocabulary: small types used across layers (code review #7, #10).

This module imports nothing from the app, so config, the engine, the service and the API can
all depend on it without pointing a dependency the wrong way. The API's OpenAPI schema is
built from these, and the frontend's TypeScript types are generated from that schema.
"""

from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Literal


class CurriculumStatus(StrEnum):
    GENERATING = "generating"  # the map is being drawn (streamed into the UI)
    DRAFT = "draft"  # drawn; the learner hasn't approved it yet
    ACTIVE = "active"  # approved: lessons can start
    FAILED = "failed"  # generation failed (see the curriculum's error)


class AuditLevel(StrEnum):
    FULL = "full"  # development: prompts, model output and learner text, verbatim
    STANDARD = "standard"  # decisions and metadata; free text reduced to its length
    OFF = "off"  # record nothing


ConceptStatus = Literal["locked", "available", "learning", "passed", "skipped", "unproven"]
ChatMode = Literal["answer", "ask"]  # answering the tutor's check, or asking the tutor
Role = Literal["tutor", "learner"]
LinkSource = Literal["search", "model"]  # how "Resources" finds links
GaugeName = Literal["signals"]  # LoadGauge implementations
LLMProvider = Literal["anthropic", "openai", "ollama", "fake"]  # "fake": canned, no model


@dataclass(frozen=True, slots=True)
class Message:
    """One message in a session or assessment conversation (stored as JSON)."""

    role: Role
    text: str
    mode: ChatMode = "answer"

    def to_json(self) -> dict[str, str]:
        return {"role": self.role, "text": self.text, "mode": self.mode}

    @classmethod
    def from_json(cls, data: dict[str, Any]) -> "Message":
        return cls(data["role"], data["text"], data["mode"])
