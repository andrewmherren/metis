"""The learning gauge as a use case (TECH_SPEC D26)."""

from app.engine import LoadReading
from app.learning.base import UseCase


class LearningGauge(UseCase):
    def reading(self) -> LoadReading:
        """How close the learner is to diminishing returns, across all their maps."""
        return self._gauge.reading()
