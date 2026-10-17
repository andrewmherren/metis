"""The learning gauge (TECH_SPEC D26)."""

from datetime import timedelta

import pytest

from app.engine.load import SignalLoadGauge, StudyEvent, Zone, load_gauge

from .conftest import T0

MIN = timedelta(minutes=1)
GAUGE = SignalLoadGauge()


def answers(start, scores, mastered=True, latency=None, every=MIN):
    return [
        StudyEvent(start + i * every, "answer", mastered, score, latency)
        for i, score in enumerate(scores)
    ]


def read(events, now=None):
    return GAUGE.read(events, now or max(e.at for e in events) + MIN)


def test_a_fresh_learner_is_green():
    reading = GAUGE.read([], T0)
    assert (reading.load, reading.zone, reading.reason) == (0, Zone.GREEN, "Fresh and ready")


def test_missing_ideas_already_mastered_turns_the_gauge_yellow_then_red():
    assert read(answers(T0, [0.9, 0.9, 0.9, 0.3])).zone is Zone.GREEN  # one slip
    yellow = read(answers(T0, [0.9, 0.9, 0.3, 0.3]))
    assert yellow.zone is Zone.YELLOW
    assert yellow.reason == "Accuracy on ideas you'd mastered is dropping"
    assert read(answers(T0, [0.9, 0.3, 0.3, 0.3])).zone is Zone.RED


def test_trends_not_single_answers_and_new_material_doesnt_count():
    assert read(answers(T0, [0.2, 0.2])).zone is Zone.GREEN  # too few to judge
    new_material = answers(T0, [0.2, 0.2, 0.2, 0.2], mastered=False)
    assert read(new_material).zone is Zone.GREEN  # not knowing new ideas isn't fatigue


def test_errors_are_judged_against_the_learners_own_baseline():
    day = timedelta(days=1)
    usual = [e for d in range(3) for e in answers(T0 + d * day, [0.9, 0.3, 0.9, 0.3, 0.9])]
    today = answers(T0 + 3 * day, [0.9, 0.3, 0.9, 0.3])
    assert read(usual + today).zone is Zone.GREEN  # 40-50% misses is normal for them
    assert read(today).zone is Zone.YELLOW  # but not against the default baseline


def test_slow_and_erratic_answers_count_once_there_is_a_baseline():
    day = timedelta(days=1)
    usual = [
        e
        for d in range(3)
        for e in answers(T0 + d * day, [None] * 5, mastered=False, latency=10_000)
    ]
    slow = [8_000, 30_000, 12_000, 40_000, 9_000, 35_000]
    today = [StudyEvent(T0 + 3 * day + i * MIN, latency_ms=ms) for i, ms in enumerate(slow)]
    reading = read(usual + today)
    assert reading.zone is Zone.YELLOW
    assert reading.reason == "You're answering more slowly than usual"
    assert read(today).zone is Zone.GREEN  # no baseline yet: latency isn't judged


def test_the_daily_reserve_drains_with_active_time_and_refills_after_sleep():
    steady = answers(T0, [None] * 150, mastered=False)  # 150 active minutes
    reading = read(steady)
    assert reading.zone is Zone.YELLOW
    assert reading.daily_low
    assert reading.reason == "You've studied about 2h 30m today"

    next_morning = steady[-1].at + timedelta(hours=9)
    assert GAUGE.read(steady, next_morning).today_minutes == 0


def test_idle_gaps_count_as_only_a_few_minutes():
    events = answers(T0, [None, None], mastered=False, every=timedelta(minutes=25))
    assert read(events).today_minutes == 1 + 5


def test_factory():
    assert isinstance(load_gauge("signals", daily_minutes=120), SignalLoadGauge)
    with pytest.raises(ValueError):
        load_gauge("tarot")  # type: ignore[arg-type]
