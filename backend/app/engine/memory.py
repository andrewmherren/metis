"""When a learned idea is due for review: a memory model per concept (TECH_SPEC D73).

The engine asks a `ReviewScheduler` two things: after a graded answer, when should this idea
come back; and right now, how likely is the learner to still recall it. The default is FSRS
(the open-source Free Spaced Repetition Scheduler behind Anki's default since 2023), which
estimates each memory's stability from the history of grades: strong answers push the next
review further out, weak ones bring it closer. `DoublingScheduler` is the rule before it
(1 day, then twice as long each time, up to 60), kept for comparison.

Which due reviews happen when (between lessons, a daily limit) is a separate question,
answered by `app/engine/reviews.py`.

Pure: callers pass `now`, and FSRS's random spreading of due dates is off, so the same
history always gives the same dates.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import IntEnum
from typing import Protocol

from fsrs import Card, Rating, Scheduler, State


class Grade(IntEnum):
    """How well a review went, in FSRS's four steps."""

    AGAIN = 1  # missed
    HARD = 2
    GOOD = 3
    EASY = 4


@dataclass(frozen=True, slots=True)
class GradeBands:
    """Our 0-1 scores as FSRS grades. The grader's rubric gives 1.0 for a clear answer, 0.8
    when a piece only came out after a follow-up, 0.5 for partly right (tutor/prompts.py)."""

    hard: float = 0.7  # below this: missed (AGAIN); also a check's pass mark
    good: float = 0.8
    easy: float = 0.95

    def __post_init__(self) -> None:
        if not 0 < self.hard <= self.good <= self.easy <= 1:
            raise ValueError("grade bands must rise within (0, 1]")

    def grade(self, score: float) -> Grade:
        if score < self.hard:
            return Grade.AGAIN
        if score < self.good:
            return Grade.HARD
        if score < self.easy:
            return Grade.GOOD
        return Grade.EASY


@dataclass(frozen=True, slots=True)
class Memory:
    """What the scheduler knows about one learned idea."""

    due: datetime
    last_review: datetime
    stability: float  # FSRS: days until recall falls to 90%; DoublingScheduler: the gap
    difficulty: float  # FSRS: 1 (easy) to 10; unused by DoublingScheduler


class ReviewScheduler(Protocol):
    def remember(self, memory: Memory | None, grade: Grade, now: datetime) -> Memory:
        """The memory after a graded review (None: the first time it was learned)."""
        ...

    def recall(self, memory: Memory, now: datetime) -> float:
        """The chance (0-1) the learner still recalls it now."""
        ...


@dataclass(frozen=True, slots=True)
class FsrsScheduler:
    """FSRS with its default weights, scheduling in whole days.

    Its minute-scale learning and relearning steps are off: a lesson already practises an
    idea within the day, so the first review comes on a later day, and a missed review
    comes back the next day rather than ten minutes later.
    """

    desired_retention: float = 0.9  # review when recall is predicted to fall to 90%
    maximum_interval_days: int = 365

    @property
    def _scheduler(self) -> Scheduler:
        return Scheduler(
            desired_retention=self.desired_retention,
            learning_steps=(),
            relearning_steps=(),
            maximum_interval=self.maximum_interval_days,
            enable_fuzzing=False,  # deterministic: the engine never draws random numbers
        )

    def remember(self, memory: Memory | None, grade: Grade, now: datetime) -> Memory:
        card, _ = self._scheduler.review_card(_card(memory), Rating(int(grade)), now)
        assert card.stability is not None and card.difficulty is not None
        return Memory(card.due, now, card.stability, card.difficulty)

    def recall(self, memory: Memory, now: datetime) -> float:
        return self._scheduler.get_card_retrievability(_card(memory), now)


def _card(memory: Memory | None) -> Card:
    if memory is None:
        return Card(card_id=0)
    return Card(
        card_id=0,
        state=State.Review,
        stability=memory.stability,
        difficulty=memory.difficulty,
        due=memory.due,
        last_review=memory.last_review,
    )


@dataclass(frozen=True, slots=True)
class DoublingScheduler:
    """The rule before FSRS (D13): 1 day, then twice as long after each pass, up to a cap;
    a miss starts over. Grades above a miss all count the same."""

    first: timedelta = timedelta(days=1)
    longest: timedelta = timedelta(days=60)

    def remember(self, memory: Memory | None, grade: Grade, now: datetime) -> Memory:
        if memory is None or grade is Grade.AGAIN:
            gap = self.first
        else:
            gap = min(timedelta(days=memory.stability) * 2, self.longest)
        return Memory(now + gap, now, gap / timedelta(days=1), 0.0)

    def recall(self, memory: Memory, now: datetime) -> float:
        # No model of forgetting: fully recalled until due, then fading by overdue share.
        overdue = (now - memory.due) / timedelta(days=max(memory.stability, 1e-9))
        return 1.0 if overdue <= 0 else max(0.0, 1.0 - overdue)


def review_scheduler(name: str = "fsrs") -> ReviewScheduler:
    match name:
        case "fsrs":
            return FsrsScheduler()
        case "doubling":
            return DoublingScheduler()
    raise ValueError(f"Unknown review scheduler {name!r}; choose fsrs or doubling")
