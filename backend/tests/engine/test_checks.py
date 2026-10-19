"""A lesson's check policy (TECH_SPEC D65): one question per key point, or the moving
average it replaced."""

from datetime import UTC, datetime

import pytest

from app.engine import (
    GradedRound,
    KeyPointChecks,
    LearnerModel,
    LessonCheck,
    MovingAverageChecks,
    Progress,
    Standing,
    check_policy,
)

T0 = datetime(2026, 10, 19, tzinfo=UTC)
POINTS = ("what a share is", "why prices move", "what a dividend is")
checks = KeyPointChecks()


def rounds(*graded: tuple[int | None, float]) -> LessonCheck:
    return LessonCheck(POINTS, tuple(GradedRound(p, s) for p, s in graded))


def test_one_question_per_point_in_order():
    check = rounds()
    assert checks.next_point(check) == 0
    assert checks.progress(check) == Progress(1, 3)
    check = rounds((0, 0.9))
    assert checks.next_point(check) == 1
    assert checks.progress(check) == Progress(2, 3)
    assert checks.understanding(check, 0.0) == pytest.approx(1 / 3)


def test_a_weak_round_asks_about_the_same_point_again():
    check = rounds((0, 0.9), (1, 0.4))
    assert checks.next_point(check) == 1
    assert not checks.passes(check, by_average=True)  # the average doesn't overrule it
    assert checks.progress(check) == Progress(2, 3)


def test_every_point_understood_passes_however_few_rounds():
    check = rounds((0, 0.9), (1, 0.7), (2, 0.8))
    assert checks.passes(check, by_average=False)
    assert checks.next_point(check) is None  # practice from here: any new angle
    assert checks.progress(check) is None
    assert checks.understanding(check, 0.0) == 1.0

    one = LessonCheck(("the one idea",), (GradedRound(0, 0.9),))
    assert checks.passes(one, by_average=False)  # a small idea: one question


def test_a_lesson_from_before_key_points_runs_on_the_average():
    legacy = LessonCheck((), (GradedRound(None, 0.9),))
    assert checks.next_point(legacy) is None
    assert checks.passes(legacy, by_average=False) is False
    assert checks.passes(legacy, by_average=True) is True
    assert checks.understanding(legacy, 0.72) == 0.72
    assert checks.progress(legacy) is None


def test_rounds_aimed_at_no_point_or_a_missing_one_cover_nothing():
    check = rounds((None, 1.0), (7, 1.0))
    assert checks.covered(check) == set()


def test_the_moving_average_policy_ignores_key_points():
    policy = MovingAverageChecks()
    check = rounds((0, 0.9), (1, 0.9), (2, 0.9))
    assert policy.next_point(check) is None
    assert policy.passes(check, by_average=False) is False
    assert policy.understanding(check, 0.4) == 0.4
    assert policy.progress(check) is None


def test_policies_by_name():
    assert isinstance(check_policy("key_points"), KeyPointChecks)
    assert isinstance(check_policy("moving_average"), MovingAverageChecks)
    with pytest.raises(ValueError):
        check_policy("vibes")
    with pytest.raises(ValueError):
        KeyPointChecks(understood=0)


# --- the learner model takes the policy's verdict ---


def test_a_lesson_the_policy_passes_is_passed_after_one_answer():
    learner = LearnerModel()
    learner.record_lesson_answer("shares", 0.9, T0, passes=True)
    assert learner.standing("shares") is Standing.PASSED
    # Raised to the threshold, so reviews start from a learned idea.
    assert learner.state("shares").mastery >= learner.policy.mastery_threshold


def test_a_lesson_the_policy_holds_back_isnt_passed_by_the_average():
    learner = LearnerModel()
    for _ in range(3):
        learner.record_lesson_answer("shares", 1.0, T0, passes=False)
    assert learner.state("shares").mastery > learner.policy.mastery_threshold
    assert learner.standing("shares") is Standing.LEARNING


def test_without_a_verdict_the_average_decides_as_before():
    learner = LearnerModel()
    learner.record_lesson_answer("shares", 1.0, T0)
    assert learner.standing("shares") is Standing.LEARNING  # 0.6: one answer isn't enough
    assert learner.average_after("shares", 0.9) >= learner.policy.mastery_threshold
    learner.record_lesson_answer("shares", 0.9, T0)
    assert learner.standing("shares") is Standing.PASSED
