"""Which due reviews happen, and when (TECH_SPEC D73).

The review scheduler (`memory.py`) says when each learned idea is due. A `ReviewDistribution`
then decides how those due reviews are spread through a learner's sessions: between
lessons or all at once, and how many in a day. It's a per-course choice the learner makes in
the course's settings. Reviews held back by the daily limit don't lose their place: the
picker always takes the one the learner is likeliest to have forgotten, so yesterday's
overdue review comes before one first due today.
"""

from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol


class ReviewMode(StrEnum):
    BETWEEN_LESSONS = "between_lessons"  # at most one review between lessons (default)
    ALL_AT_ONCE = "all_at_once"  # every due review before new material, as it used to be


REVIEW_LIMITS = (3, 5, 10, None)  # the choices offered per course; None: no limit
DEFAULT_REVIEW_LIMIT = 5


class ReviewDistribution(Protocol):
    def allows(self, reviews_today: int, after_lesson: bool, lesson_waiting: bool) -> bool:
        """Whether a review may come now.

        `reviews_today`: reviews (early ones included) already finished today.
        `after_lesson`: the session before this one was a lesson, not a quick check.
        `lesson_waiting`: there's a lesson to give instead.
        """
        ...

    def limit_reached(self, reviews_today: int) -> bool: ...


@dataclass(frozen=True, slots=True)
class _Limit:
    limit: int | None = DEFAULT_REVIEW_LIMIT

    def __post_init__(self) -> None:
        if self.limit is not None and self.limit < 1:
            raise ValueError("a daily review limit must be at least 1")

    def limit_reached(self, reviews_today: int) -> bool:
        return self.limit is not None and reviews_today >= self.limit


@dataclass(frozen=True, slots=True)
class BetweenLessons(_Limit):
    """One review, then a lesson, then the next review, until the day's limit. Back to back
    only when there's no lesson to give instead."""

    def allows(self, reviews_today: int, after_lesson: bool, lesson_waiting: bool) -> bool:
        if self.limit_reached(reviews_today):
            return False
        return after_lesson or not lesson_waiting


@dataclass(frozen=True, slots=True)
class AllAtOnce(_Limit):
    """Every due review first, up to the day's limit, then lessons."""

    def allows(self, reviews_today: int, after_lesson: bool, lesson_waiting: bool) -> bool:
        return not self.limit_reached(reviews_today)


def review_distribution(
    mode: ReviewMode = ReviewMode.BETWEEN_LESSONS, limit: int | None = DEFAULT_REVIEW_LIMIT
) -> ReviewDistribution:
    match mode:
        case ReviewMode.BETWEEN_LESSONS:
            return BetweenLessons(limit)
        case ReviewMode.ALL_AT_ONCE:
            return AllAtOnce(limit)
    raise ValueError(f"Unknown review mode {mode!r}")
