"""Parking lot: questions that jump ahead, attached to the concept that will answer them.

The learner gets a one-line answer now; the full question resurfaces when its concept is taught.
"""

from dataclasses import dataclass
from datetime import datetime

from app.engine.graph import ConceptGraph


@dataclass(frozen=True, slots=True)
class ParkedQuestion:
    question: str
    concept_id: str
    asked_at: datetime


class ParkingLot:
    def __init__(self, graph: ConceptGraph) -> None:
        self._graph = graph
        self._questions: list[ParkedQuestion] = []

    def park(self, question: str, concept_id: str, now: datetime) -> ParkedQuestion:
        if concept_id not in self._graph:
            raise KeyError(f"Unknown concept: {concept_id!r}")
        if not question.strip():
            raise ValueError("Question must not be empty")
        parked = ParkedQuestion(question.strip(), concept_id, now)
        self._questions.append(parked)
        return parked

    def questions_for(self, concept_id: str) -> list[ParkedQuestion]:
        return [q for q in self._questions if q.concept_id == concept_id]

    def release(self, concept_id: str) -> list[ParkedQuestion]:
        """Remove and return a concept's questions, e.g. once its lesson has addressed them."""
        released = self.questions_for(concept_id)
        self._questions = [q for q in self._questions if q.concept_id != concept_id]
        return released

    def __len__(self) -> int:
        return len(self._questions)
