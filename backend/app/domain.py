"""Shared vocabulary: small types used across layers (TECH_SPEC D31).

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


class Complexity(StrEnum):
    """How demanding lessons are, per map (TECH_SPEC D28). New maps start at medium (D53)."""

    EASY = "easy"  # plain words for adult beginners, ~150-word lessons
    MEDIUM = "medium"  # the field's terms, denser lessons, questions that apply the idea
    HARD = "hard"  # university level: precise, dense, questions about trade-offs and edge cases


class FeedbackContext(StrEnum):
    """How much context a learner sends with feedback (TECH_SPEC D29)."""

    NONE = "none"  # just the note
    ANONYMOUS = "anonymous"  # the screen and learning state; nothing typed; no identity
    FULL = "full"  # everything, with who and where, so we can reproduce and follow up


class AuditLevel(StrEnum):
    FULL = "full"  # development: prompts, model output and learner text, verbatim
    STANDARD = "standard"  # decisions and metadata; free text reduced to its length
    OFF = "off"  # record nothing


ConceptStatus = Literal["locked", "available", "learning", "passed", "skipped", "unproven"]
ChatMode = Literal["answer", "ask"]  # answering the tutor's check, or asking the tutor
Role = Literal["tutor", "learner"]
LinkSource = Literal["search", "model"]  # how "Resources" finds links
GaugeName = Literal["signals"]  # LoadGauge implementations
LessonChecksName = Literal["key_points", "moving_average"]  # CheckPolicy (TECH_SPEC D65)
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


class LearnerKind(StrEnum):
    ANONYMOUS = "anonymous"  # identified by a browser cookie; limited (TECH_SPEC D27)
    ACCOUNT = "account"  # signed in through the identity provider


ThemeChoice = Literal["system", "light", "dark"]
AuthProviderName = Literal["none", "keycloak", "cognito"]  # OIDC presets (TECH_SPEC D27)
# Scanners for personal information in what learners send (TECH_SPEC D62)
PersonalInfoCheckName = Literal["patterns", "none"]  # layer 1
PersonalInfoDeepCheckName = Literal["none", "comprehend"]  # layer 2, behind its flag
PaymentsName = Literal["none"]  # PaymentProvider implementations; Stripe is the plan


@dataclass(frozen=True, slots=True)
class LearnerSettings:
    """Account-wide settings: they apply to every map the learner has."""

    theme: ThemeChoice = "system"
    # What the audit trail may record about this learner (off by default; TECH_SPEC D27):
    # off, "standard" (decisions only, nothing they typed), or full.
    audit_level: AuditLevel = AuditLevel.OFF

    def to_json(self) -> dict[str, str]:
        return {"theme": self.theme, "audit_level": self.audit_level.value}

    @classmethod
    def from_json(cls, data: dict[str, Any] | None) -> "LearnerSettings":
        data = data or {}
        return cls(
            theme=data.get("theme", "system"),
            audit_level=AuditLevel(data.get("audit_level", AuditLevel.OFF)),
        )
