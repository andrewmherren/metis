"""How a lesson's knowledge check runs (TECH_SPEC D65): how many questions it asks, what
each one is about, how sure the tutor is, and when the lesson is passed.

A lesson comes with 1-3 key points from its writer. The policy turns the graded rounds so far
into decisions; the tutor only writes the questions and grades the answers. Swappable, like
the other policies (built from the LESSON_CHECKS setting in app/learning/policies.py):
- `KeyPointChecks` (the default): one question per key point, in order. A point is covered
  when a round on it is graded as understood; a weak round asks about the same point again,
  with a fresh question. The lesson passes once every point is covered.
- `MovingAverageChecks` (before D65): every round folds into a moving average of scores, and
  the lesson passes when it crosses the mastery threshold. Two rounds at the least.

Lessons written before key points existed have none; both policies then fall back to the
moving average, so they finish the way they started.

Pure: no I/O, no clock.
"""

from dataclasses import dataclass
from typing import Protocol

MAX_KEY_POINTS = 3


@dataclass(frozen=True, slots=True)
class GradedRound:
    """One finished round of a lesson's check: the key point it asked about (None when the
    policy didn't aim it at one) and its grade."""

    point: int | None
    score: float


@dataclass(frozen=True, slots=True)
class LessonCheck:
    """A lesson's check so far: its key points and its graded rounds, oldest first."""

    points: tuple[str, ...] = ()
    rounds: tuple[GradedRound, ...] = ()

    def after(self, graded: GradedRound) -> "LessonCheck":
        return LessonCheck(self.points, (*self.rounds, graded))


@dataclass(frozen=True, slots=True)
class Progress:
    """For the learner: "Question 2 of 3"."""

    question: int
    of: int


class CheckPolicy(Protocol):
    def next_point(self, check: LessonCheck) -> int | None:
        """The key point the next question should be about; None for any new angle (no key
        points, or all of them covered: practice)."""
        ...

    def passes(self, check: LessonCheck, by_average: bool) -> bool:
        """Whether the lesson is passed after these rounds. `by_average` is what the moving
        average of scores says (the learner model's own rule)."""
        ...

    def understanding(self, check: LessonCheck, by_average: float) -> float:
        """0..1, for the meter. `by_average` is the moving average's share of the way to
        mastery."""
        ...

    def progress(self, check: LessonCheck) -> Progress | None:
        """Which question this is, when the policy counts them."""
        ...


@dataclass(frozen=True)
class MovingAverageChecks:
    """Before D65: no aim per question; the moving average decides."""

    def next_point(self, check: LessonCheck) -> int | None:
        return None

    def passes(self, check: LessonCheck, by_average: bool) -> bool:
        return by_average

    def understanding(self, check: LessonCheck, by_average: float) -> float:
        return by_average

    def progress(self, check: LessonCheck) -> Progress | None:
        return None


@dataclass(frozen=True)
class KeyPointChecks:
    """One question per key point; every point understood passes the lesson (D65)."""

    understood: float = 0.7  # a round's grade that covers its point: the passing score

    def __post_init__(self) -> None:
        if not 0 < self.understood <= 1:
            raise ValueError(f"understood must be in (0, 1], got {self.understood}")

    def covered(self, check: LessonCheck) -> set[int]:
        return {
            r.point
            for r in check.rounds
            if r.point is not None and r.point < len(check.points) and r.score >= self.understood
        }

    def next_point(self, check: LessonCheck) -> int | None:
        covered = self.covered(check)
        # In order, so a weak round's point comes straight back.
        return next((i for i in range(len(check.points)) if i not in covered), None)

    def passes(self, check: LessonCheck, by_average: bool) -> bool:
        if not check.points:
            return by_average  # a lesson from before key points
        return len(self.covered(check)) == len(check.points)

    def understanding(self, check: LessonCheck, by_average: float) -> float:
        if not check.points:
            return by_average
        return len(self.covered(check)) / len(check.points)

    def progress(self, check: LessonCheck) -> Progress | None:
        if not check.points:
            return None
        covered = len(self.covered(check))
        if covered == len(check.points):
            return None  # passed: the learner chooses what's next
        return Progress(covered + 1, len(check.points))


def check_policy(name: str, understood: float = 0.7) -> CheckPolicy:
    if name == "key_points":
        return KeyPointChecks(understood)
    if name == "moving_average":
        return MovingAverageChecks()
    raise ValueError(f"Unknown lesson check policy: {name}")
