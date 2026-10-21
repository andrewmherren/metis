"""Learner model: per-concept standing, mastery estimate, and spaced-review schedule.

Standing (TECH_SPEC D17):
- NEW → LEARNING → PASSED through lessons. Lesson answers feed an exponential moving
  average of graded scores; it takes two strong answers in a row to reach the threshold.
- SKIPPED: jumped over when the learner passed a check on a more advanced concept.
- UNPROVEN: a check wasn't passed, but the learner moved on anyway.
SKIPPED, UNPROVEN and PASSED all "clear" a concept as a prerequisite. SKIPPED and UNPROVEN
concepts come back as verification checks; passing one makes it PASSED. So does passing a
lesson on something built on a SKIPPED concept: that's evidence it's known (`confirm`,
TECH_SPEC D37).

Single checks (placement, review, verification) pass or fail on one graded conversation.
PASSED concepts come back for review when their `Memory` says they're due: a
`ReviewScheduler` (FSRS by default, TECH_SPEC D73) sets that from how well each answer went.

All tuning lives in `MasteryPolicy` and the scheduler; the picker only uses the public
queries, so either could be swapped without touching it.
"""

from dataclasses import dataclass, field, replace
from datetime import datetime
from enum import StrEnum

from app.engine.memory import FsrsScheduler, Grade, GradeBands, Memory, ReviewScheduler


class Standing(StrEnum):
    NEW = "new"
    LEARNING = "learning"
    PASSED = "passed"
    SKIPPED = "skipped"
    UNPROVEN = "unproven"


CLEARED = frozenset({Standing.PASSED, Standing.SKIPPED, Standing.UNPROVEN})
# Per-learner priority multiplier (TECH_SPEC D24): far down if they already have most of what
# a concept offers, up to double for keen interest or shaky footing. One range, used everywhere.
MIN_PRIORITY_ADJUSTMENT = 0.2
MAX_PRIORITY_ADJUSTMENT = 2.0
NEEDS_VERIFICATION = frozenset({Standing.SKIPPED, Standing.UNPROVEN})


@dataclass(frozen=True, slots=True)
class MasteryPolicy:
    learning_rate: float = 0.6  # weight of the newest score in the moving average
    # Two strong answers (~0.9 each, typical of a real grader) reach 0.756; two "mostly right"
    # answers (0.7) reach only 0.588, so they need more practice.
    mastery_threshold: float = 0.75  # lesson mastery at or above this → PASSED
    # How a score grades a review; its lowest band is also the pass mark for a single check.
    grades: GradeBands = field(default_factory=GradeBands)

    def __post_init__(self) -> None:
        for name in ("learning_rate", "mastery_threshold"):
            value = getattr(self, name)
            if not 0 < value <= 1:
                raise ValueError(f"{name} must be in (0, 1], got {value}")

    @property
    def passing_score(self) -> float:
        """A single check scoring at least this passes."""
        return self.grades.hard


@dataclass(frozen=True, slots=True)
class ConceptState:
    standing: Standing = Standing.NEW
    mastery: float = 0.0
    attempts: int = 0
    last_seen: datetime | None = None
    # The review schedule's memory of it, from the first time it was learned. Kept while
    # UNPROVEN too, so passing again builds on its history.
    memory: Memory | None = None
    # How much this concept matters to this learner relative to the map's scores, e.g. up
    # for interest, far down if they already have most of what it offers (TECH_SPEC D24).
    priority_adjustment: float = 1.0

    @property
    def next_review(self) -> datetime | None:
        """When it's due for review: only learned (PASSED) concepts have one."""
        if self.standing is Standing.PASSED and self.memory is not None:
            return self.memory.due
        return None


class LearnerModel:
    def __init__(
        self, policy: MasteryPolicy | None = None, scheduler: ReviewScheduler | None = None
    ) -> None:
        self.policy = policy or MasteryPolicy()
        self.scheduler: ReviewScheduler = scheduler or FsrsScheduler()
        self._states: dict[str, ConceptState] = {}

    # --- queries ---

    def state(self, concept_id: str) -> ConceptState:
        return self._states.get(concept_id, ConceptState())

    def standing(self, concept_id: str) -> Standing:
        return self.state(concept_id).standing

    def states(self) -> dict[str, ConceptState]:
        """Every concept with recorded state (a snapshot, for persistence)."""
        return dict(self._states)

    def passed(self) -> frozenset[str]:
        return self._with(lambda s: s.standing is Standing.PASSED)

    def cleared(self) -> frozenset[str]:
        """Concepts that satisfy prerequisites: passed, skipped, or moved on from."""
        return self._with(lambda s: s.standing in CLEARED)

    def is_due_for_review(self, concept_id: str, now: datetime) -> bool:
        next_review = self.state(concept_id).next_review
        return next_review is not None and next_review <= now

    def recall(self, concept_id: str, now: datetime) -> float:
        """The chance the learner still recalls a learned concept (1.0 without a memory)."""
        memory = self.state(concept_id).memory
        return 1.0 if memory is None else self.scheduler.recall(memory, now)

    # --- updates ---

    def restore(self, concept_id: str, state: ConceptState) -> None:
        """Load previously persisted state as-is (no rescheduling)."""
        self._states[concept_id] = state

    def average_after(self, concept_id: str, score: float) -> float:
        """The moving average of lesson scores if this one were added."""
        previous = self.state(concept_id).mastery
        return previous + self.policy.learning_rate * (score - previous)

    def record_lesson_answer(
        self, concept_id: str, score: float, now: datetime, passes: bool | None = None
    ) -> ConceptState:
        """Fold a lesson's graded answer into the moving average. PASSED once it's high
        enough, or as `passes` says when the lesson's check policy decides (D65); passing
        that way raises the average to the threshold, for the reviews that follow."""
        _check_unit_interval("score", score)
        previous = self.state(concept_id)
        mastery = self.average_after(concept_id, score)
        state = replace(previous, mastery=mastery, attempts=previous.attempts + 1, last_seen=now)
        if previous.standing is Standing.PASSED:
            return self._set(concept_id, self._check_result(state, score, now))
        if passes if passes is not None else mastery >= self.policy.mastery_threshold:
            state = replace(state, mastery=max(mastery, self.policy.mastery_threshold))
            return self._set(concept_id, self._pass(state, score, now))
        # Still working on it. An UNPROVEN concept stays cleared while it's being re-taught.
        standing = (
            Standing.UNPROVEN if previous.standing in NEEDS_VERIFICATION else Standing.LEARNING
        )
        return self._set(concept_id, replace(state, standing=standing))

    def record_check(self, concept_id: str, score: float, now: datetime) -> ConceptState:
        """A single knowledge check (placement, review, verification): pass or not."""
        _check_unit_interval("score", score)
        previous = self.state(concept_id)
        mastery = previous.mastery + self.policy.learning_rate * (score - previous.mastery)
        state = replace(previous, mastery=mastery, attempts=previous.attempts + 1, last_seen=now)
        return self._set(concept_id, self._check_result(state, score, now))

    def record_early_review(self, concept_id: str, score: float, now: datetime) -> ConceptState:
        """A review of a learned concept before it's due (TECH_SPEC D73, once D26's refresher).

        It counts as a review for the schedule, but never changes the standing: it often
        comes when the learner is tiring, and a tired miss shouldn't undo what they learned.
        A miss just brings the next review closer, as the scheduler decides.
        """
        _check_unit_interval("score", score)
        previous = self.state(concept_id)
        state = replace(previous, attempts=previous.attempts + 1, last_seen=now)
        if previous.standing is Standing.PASSED:
            state = replace(state, memory=self._remember(previous.memory, score, now))
        return self._set(concept_id, state)

    def skip(self, concept_id: str) -> None:
        """Jumped over by passing something more advanced. Never downgrades a cleared concept."""
        if self.standing(concept_id) not in CLEARED:
            self._set(concept_id, replace(self.state(concept_id), standing=Standing.SKIPPED))

    def confirm(self, concept_id: str, now: datetime) -> bool:
        """A skipped concept shown known by passing something built on it: now PASSED, with
        its first review scheduled as for a good answer. Returns whether it changed."""
        previous = self.state(concept_id)
        if previous.standing is not Standing.SKIPPED:
            return False
        state = replace(previous, mastery=max(previous.mastery, self.policy.mastery_threshold))
        self._set(concept_id, self._pass(state, self.policy.grades.good, now))
        return True

    def adjust_priority(self, concept_id: str, factor: float) -> None:
        """Set this learner's priority multiplier for a concept (from an assessment)."""
        if not MIN_PRIORITY_ADJUSTMENT <= factor <= MAX_PRIORITY_ADJUSTMENT:
            raise ValueError(
                f"factor must be in [{MIN_PRIORITY_ADJUSTMENT}, {MAX_PRIORITY_ADJUSTMENT}], "
                f"got {factor}"
            )
        self._set(concept_id, replace(self.state(concept_id), priority_adjustment=factor))

    def move_on(self, concept_id: str) -> None:
        """The learner chose to advance without passing; it stays cleared but unproven."""
        if self.standing(concept_id) is not Standing.PASSED:
            self._set(concept_id, replace(self.state(concept_id), standing=Standing.UNPROVEN))

    # --- internals ---

    def _check_result(self, state: ConceptState, score: float, now: datetime) -> ConceptState:
        if score >= self.policy.passing_score:
            mastery = max(state.mastery, self.policy.mastery_threshold)
            return self._pass(replace(state, mastery=mastery), score, now)
        # Missed: "keep practicing". A learned concept's memory takes the lapse, so passing
        # again later starts from a shorter gap.
        memory = state.memory and self._remember(state.memory, score, now)
        return replace(state, standing=Standing.UNPROVEN, memory=memory)

    def _pass(self, state: ConceptState, score: float, now: datetime) -> ConceptState:
        memory = self._remember(state.memory, score, now)
        return replace(state, standing=Standing.PASSED, memory=memory)

    def _remember(self, memory: Memory | None, score: float, now: datetime) -> Memory:
        grade: Grade = self.policy.grades.grade(score)
        return self.scheduler.remember(memory, grade, now)

    def _set(self, concept_id: str, state: ConceptState) -> ConceptState:
        self._states[concept_id] = state
        return state

    def _with(self, predicate) -> frozenset[str]:
        return frozenset(cid for cid, s in self._states.items() if predicate(s))


def _check_unit_interval(name: str, value: float) -> None:
    if not 0 <= value <= 1:
        raise ValueError(f"{name} must be between 0 and 1, got {value}")
