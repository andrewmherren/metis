from datetime import timedelta

import pytest

from app.engine.memory import DoublingScheduler, FsrsScheduler, Grade, GradeBands, review_scheduler

from .conftest import T0

DAY = timedelta(days=1)


@pytest.mark.parametrize(
    ("score", "grade"),
    [
        (0.0, Grade.AGAIN),
        (0.69, Grade.AGAIN),
        (0.7, Grade.HARD),
        (0.8, Grade.GOOD),  # right after a follow-up, by the grader's rubric
        (0.9, Grade.GOOD),
        (0.95, Grade.EASY),
        (1.0, Grade.EASY),  # clear and unprompted
    ],
)
def test_scores_map_to_grades_by_band(score, grade):
    assert GradeBands().grade(score) is grade


@pytest.mark.parametrize(
    "bands", [{"hard": 0}, {"hard": 0.9, "good": 0.8}, {"good": 0.9, "easy": 0.85}, {"easy": 1.1}]
)
def test_bands_must_rise_within_zero_to_one(bands):
    with pytest.raises(ValueError):
        GradeBands(**bands)


def test_fsrs_schedules_in_whole_days_and_the_same_history_gives_the_same_date():
    scheduler = FsrsScheduler()
    first = scheduler.remember(None, Grade.GOOD, T0)
    assert first == scheduler.remember(None, Grade.GOOD, T0)  # no random spreading
    assert first.last_review == T0
    gap = first.due - T0
    assert gap >= DAY and gap % DAY == timedelta(0)


def test_fsrs_grades_order_the_first_gap():
    scheduler = FsrsScheduler()
    gaps = [scheduler.remember(None, grade, T0).due - T0 for grade in Grade]
    assert gaps == sorted(gaps)
    assert gaps[0] == DAY  # a miss comes back the next day, not in minutes


def test_fsrs_never_schedules_past_its_maximum():
    scheduler = FsrsScheduler(maximum_interval_days=30)
    memory = scheduler.remember(None, Grade.EASY, T0)
    for _ in range(5):
        memory = scheduler.remember(memory, Grade.EASY, memory.due)
    assert memory.due - memory.last_review <= 30 * DAY


def test_fsrs_recall_is_high_when_due_and_lower_when_overdue():
    scheduler = FsrsScheduler()
    memory = scheduler.remember(None, Grade.GOOD, T0)
    at_due = scheduler.recall(memory, memory.due)
    assert at_due == pytest.approx(0.9, abs=0.02)  # it's due when recall falls to 90%
    assert scheduler.recall(memory, memory.due + 3 * DAY) < at_due


def test_doubling_starts_at_a_day_doubles_on_success_and_starts_over_on_a_miss():
    scheduler = DoublingScheduler(longest=timedelta(days=5))
    memory = scheduler.remember(None, Grade.EASY, T0)
    gaps = [memory.due - T0]
    for _ in range(3):
        memory = scheduler.remember(memory, Grade.HARD, memory.due)
        gaps.append(memory.due - memory.last_review)
    assert gaps == [DAY, 2 * DAY, 4 * DAY, 5 * DAY]
    memory = scheduler.remember(memory, Grade.AGAIN, memory.due)
    assert memory.due - memory.last_review == DAY
    assert scheduler.recall(memory, memory.due) == 1.0
    assert scheduler.recall(memory, memory.due + DAY // 2) == pytest.approx(0.5)


def test_schedulers_by_name():
    assert isinstance(review_scheduler("fsrs"), FsrsScheduler)
    assert isinstance(review_scheduler("doubling"), DoublingScheduler)
    with pytest.raises(ValueError):
        review_scheduler("leitner")
