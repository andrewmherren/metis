from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True, slots=True)
class Turn:
    """One message in a knowledge-check conversation."""

    role: Literal["tutor", "learner"]
    text: str
