from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True, slots=True)
class Turn:
    """One message in a lesson conversation."""

    role: Literal["tutor", "learner"]
    text: str
    # "answer": the knowledge check; "ask": the learner's own questions (TECH_SPEC D21)
    mode: Literal["answer", "ask"] = "answer"


@dataclass(frozen=True, slots=True)
class SessionEvidence:
    """What a recent session showed about the learner, for reassessment (TECH_SPEC D24)."""

    concept_id: str
    reason: str  # engine.Reason value: new, review, retrieval...
    score: float | None  # the last graded round, if any
    misconceptions: tuple[str, ...]
    answers: tuple[str, ...]  # what the learner wrote, in order
    questions: tuple[str, ...]  # what they asked of their own accord
