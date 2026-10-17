"""Learner model: per-concept mastery estimates and spaced-review scheduling.

Deliberately simple for Stage 1:
- Mastery is an exponential moving average of graded answer scores (0..1). Recent answers
  count most, and one lucky answer isn't enough: with the default policy it takes two strong
  answers in a row to cross the mastery threshold.
- Mastered concepts are scheduled for review with a doubling interval (Leitner-style). A
  passed review doubles the interval; a failed review drags mastery down, which can send the
  concept back to being taught.

All tuning lives in `MasteryPolicy`, and callers only use `record_answer` / `seed` / queries,
so this can later be swapped for Bayesian Knowledge Tracing or FSRS without touching the picker.
"""

from dataclasses import dataclass, replace
from datetime import datetime, timedelta


@dataclass(frozen=True, slots=True)
class MasteryPolicy:
    learning_rate: float = 0.6  # weight of the newest score in the moving average
    # Two strong answers (~0.9 each, typical of a real grader) reach 0.756; two "mostly right"
    # answers (0.7) reach only 0.588, so they need more practice.
    mastery_threshold: float = 0.75  # mastery at or above this counts as "mastered"
    passing_score: float = 0.7  # a review scoring at least this counts as passed
    first_review_interval: timedelta = timedelta(days=1)
    max_review_interval: timedelta = timedelta(days=60)

    def __post_init__(self) -> None:
        for name in ("learning_rate", "mastery_threshold", "passing_score"):
            value = getattr(self, name)
            if not 0 < value <= 1:
                raise ValueError(f"{name} must be in (0, 1], got {value}")
        if self.first_review_interval > self.max_review_interval:
            raise ValueError("first_review_interval cannot exceed max_review_interval")


@dataclass(frozen=True, slots=True)
class ConceptState:
    mastery: float = 0.0
    attempts: int = 0
    last_seen: datetime | None = None
    review_interval: timedelta | None = None  # set only while mastered
    next_review: datetime | None = None  # set only while mastered


class LearnerModel:
    def __init__(self, policy: MasteryPolicy | None = None) -> None:
        self.policy = policy or MasteryPolicy()
        self._states: dict[str, ConceptState] = {}

    def state(self, concept_id: str) -> ConceptState:
        return self._states.get(concept_id, ConceptState())

    def states(self) -> dict[str, ConceptState]:
        """Every concept with recorded state (a snapshot, for persistence)."""
        return dict(self._states)

    def restore(self, concept_id: str, state: ConceptState) -> None:
        """Load previously persisted state as-is (no rescheduling)."""
        self._states[concept_id] = state

    def is_mastered(self, concept_id: str) -> bool:
        return self.state(concept_id).mastery >= self.policy.mastery_threshold

    def mastered(self) -> frozenset[str]:
        return frozenset(cid for cid in self._states if self.is_mastered(cid))

    def is_due_for_review(self, concept_id: str, now: datetime) -> bool:
        next_review = self.state(concept_id).next_review
        return next_review is not None and next_review <= now

    def seed(self, concept_id: str, mastery: float, now: datetime) -> None:
        """Set an initial estimate from the placement diagnostic (doesn't count as an attempt)."""
        _check_unit_interval("mastery", mastery)
        state = replace(self.state(concept_id), mastery=mastery)
        self._states[concept_id] = self._schedule(state, now, review_passed=False)

    def record_answer(self, concept_id: str, score: float, now: datetime) -> ConceptState:
        """Fold a graded answer (0 = wrong, 1 = fully correct) into the estimate."""
        _check_unit_interval("score", score)
        previous = self.state(concept_id)
        was_mastered = previous.mastery >= self.policy.mastery_threshold
        mastery = previous.mastery + self.policy.learning_rate * (score - previous.mastery)
        state = replace(previous, mastery=mastery, attempts=previous.attempts + 1, last_seen=now)
        review_passed = was_mastered and score >= self.policy.passing_score
        self._states[concept_id] = self._schedule(state, now, review_passed)
        return self._states[concept_id]

    def _schedule(self, state: ConceptState, now: datetime, review_passed: bool) -> ConceptState:
        if state.mastery < self.policy.mastery_threshold:
            return replace(state, review_interval=None, next_review=None)
        if review_passed and state.review_interval is not None:
            interval = min(state.review_interval * 2, self.policy.max_review_interval)
        else:
            interval = self.policy.first_review_interval
        return replace(state, review_interval=interval, next_review=now + interval)


def _check_unit_interval(name: str, value: float) -> None:
    if not 0 <= value <= 1:
        raise ValueError(f"{name} must be between 0 and 1, got {value}")
