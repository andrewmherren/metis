"""Session rules (TECH_SPEC D21, D31)."""

import pytest

from app.engine import LearnerModel, Reason, SessionPolicy, Standing, is_quick_check

from .conftest import T0

POLICY = SessionPolicy()


def test_quick_checks_are_the_single_round_kinds():
    assert {r for r in Reason if is_quick_check(r)} == {
        Reason.REVIEW,
        Reason.VERIFY,
        Reason.PROBE,
        Reason.RETRIEVAL,
    }


def test_probes_get_fewer_follow_ups_than_other_checks():
    assert not POLICY.must_finish_round(Reason.NEW, 1)
    assert POLICY.must_finish_round(Reason.NEW, 2)
    assert POLICY.must_finish_round(Reason.PROBE, 1)


def test_lesson_rounds_count_until_passed_then_become_practice(investing):
    learner = LearnerModel()
    first = POLICY.grade_round(investing, learner, "shares", Reason.NEW, 0.9, T0)
    assert (first.counted, first.finishes_session) == (True, False)
    POLICY.grade_round(investing, learner, "shares", Reason.CONTINUE, 0.9, T0)
    assert learner.standing("shares") is Standing.PASSED

    practice = POLICY.grade_round(investing, learner, "shares", Reason.CONTINUE, 0.0, T0)
    assert not practice.counted
    assert learner.standing("shares") is Standing.PASSED  # practice can't lower it


def test_quick_checks_finish_after_one_round_and_record_the_right_way(investing):
    learner = LearnerModel()
    probe = POLICY.grade_round(investing, learner, "markets", Reason.PROBE, 0.9, T0)
    assert (probe.finishes_session, probe.probe_known) == (True, True)
    assert learner.standing("shares") is Standing.SKIPPED  # knowing it implies its basics

    learner.record_check("price", 1.0, T0)
    POLICY.grade_round(investing, learner, "price", Reason.RETRIEVAL, 0.1, T0)
    assert learner.standing("price") is Standing.PASSED  # a missed refresher never demotes


def test_a_passed_lesson_confirms_skipped_foundations_but_a_quick_check_does_not(investing):
    learner = LearnerModel()
    learner.skip("shares")
    POLICY.grade_round(investing, learner, "markets", Reason.VERIFY, 0.9, T0)
    assert learner.standing("shares") is Standing.SKIPPED  # one check: still to verify

    learner = LearnerModel()
    learner.skip("shares")
    POLICY.grade_round(investing, learner, "markets", Reason.NEW, 0.9, T0)
    passed = POLICY.grade_round(investing, learner, "markets", Reason.CONTINUE, 0.9, T0)
    assert passed.confirmed == ("shares",)
    assert learner.standing("shares") is Standing.PASSED  # the lesson showed it (D37)
    assert learner.state("shares").next_review is not None  # and it gets reviews


def test_confidence_and_the_ways_out(investing):
    learner = LearnerModel()
    learner.record_lesson_answer("shares", 0.9, T0)
    assert POLICY.confidence(learner, "shares") == pytest.approx(0.54 / 0.75)
    assert POLICY.can_move_on(Reason.NEW, learner.standing("shares"))
    assert not POLICY.can_advance(Reason.NEW, learner.standing("shares"))

    assert POLICY.can_advance(Reason.CONTINUE, Standing.PASSED)
    assert not POLICY.can_advance(Reason.REVIEW, Standing.PASSED)  # quick checks just end
    assert not POLICY.can_move_on(Reason.VERIFY, Standing.SKIPPED)


def test_a_lesson_asks_again_until_passed_then_the_learner_chooses():
    assert POLICY.asks_again(Reason.NEW, Standing.LEARNING)
    assert not POLICY.asks_again(Reason.NEW, Standing.PASSED)
    assert not POLICY.asks_again(Reason.RETRIEVAL, Standing.LEARNING)  # one round only


def test_follow_up_limits_must_be_sensible():
    with pytest.raises(ValueError):
        SessionPolicy(max_follow_ups=-1)
