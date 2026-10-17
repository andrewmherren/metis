from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True, slots=True)
class Turn:
    """One message in a lesson conversation."""

    role: Literal["tutor", "learner"]
    text: str
    # "answer": the knowledge check; "ask": the learner's own questions (TECH_SPEC D21)
    mode: Literal["answer", "ask"] = "answer"
