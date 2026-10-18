from datetime import timedelta

import pytest

from app.engine import LearnerModel, MasteryPolicy, Standing

from .conftest import T0

DAY = timedelta(days=1)


def learn(learner: LearnerModel, cid: str, now=T0) -> None:
    learner.record_lesson_answer(cid, 1.0, now)
    learner.record_lesson_answer(cid, 1.0, now)
    assert learner.standing(cid) is Standing.PASSED


def test_unseen_concept_is_new():
    state = LearnerModel().state("anything")
    assert (state.standing, state.mastery, state.attempts) == (Standing.NEW, 0.0, 0)


# --- lessons ---


def test_one_strong_answer_is_learning_two_pass():
    learner = LearnerModel()
    learner.record_lesson_answer("shares", 1.0, T0)
    assert learner.state("shares").mastery == pytest.approx(0.6)
    assert learner.standing("shares") is Standing.LEARNING

    learner.record_lesson_answer("shares", 1.0, T0)
    assert learner.standing("shares") is Standing.PASSED
    assert learner.passed() == learner.cleared() == {"shares"}


def test_two_realistic_strong_answers_pass_but_two_mostly_right_ones_do_not():
    learner = LearnerModel()
    for cid, score in [("strong", 0.9), ("ok", 0.7)]:
        learner.record_lesson_answer(cid, score, T0)
        learner.record_lesson_answer(cid, score, T0)
    assert learner.standing("strong") is Standing.PASSED
    assert learner.standing("ok") is Standing.LEARNING


def test_lesson_answers_track_attempts_and_last_seen():
    state = LearnerModel().record_lesson_answer("shares", 0.3, T0 + DAY)
    assert (state.attempts, state.last_seen) == (1, T0 + DAY)


def test_passing_schedules_the_first_review():
    learner = LearnerModel()
    learn(learner, "shares")
    assert learner.state("shares").next_review == T0 + DAY
    assert not learner.is_due_for_review("shares", T0 + DAY - timedelta(seconds=1))
    assert learner.is_due_for_review("shares", T0 + DAY)


def test_reteaching_an_unproven_concept_keeps_it_cleared_until_passed():
    learner = LearnerModel()
    learner.record_check("pe_ratio", 0.2, T0)
    learner.record_lesson_answer("pe_ratio", 0.5, T0)
    assert learner.standing("pe_ratio") is Standing.UNPROVEN
    learner.record_lesson_answer("pe_ratio", 1.0, T0)
    learner.record_lesson_answer("pe_ratio", 1.0, T0)
    assert learner.standing("pe_ratio") is Standing.PASSED


# --- single checks ---


def test_a_passing_check_passes_at_once_with_at_least_threshold_mastery():
    learner = LearnerModel()
    state = learner.record_check("shares", 0.7, T0)
    assert state.standing is Standing.PASSED
    assert state.mastery >= learner.policy.mastery_threshold
    assert state.next_review == T0 + DAY


def test_a_failed_check_is_unproven_but_still_cleared():
    learner = LearnerModel()
    state = learner.record_check("shares", 0.4, T0)
    assert state.standing is Standing.UNPROVEN
    assert state.next_review is None
    assert learner.cleared() == {"shares"}
    assert learner.passed() == frozenset()


def test_passed_reviews_double_the_interval_up_to_the_cap():
    learner = LearnerModel(MasteryPolicy(max_review_interval=timedelta(days=5)))
    learn(learner, "shares")
    intervals = []
    for _ in range(4):
        now = learner.state("shares").next_review
        assert now is not None
        intervals.append(learner.record_check("shares", 1.0, now).review_interval)
    assert intervals == [2 * DAY, 4 * DAY, 5 * DAY, 5 * DAY]


def test_failed_review_becomes_unproven_not_relearning():
    learner = LearnerModel()
    learn(learner, "shares")
    state = learner.record_check("shares", 0.0, T0 + DAY)
    assert state.standing is Standing.UNPROVEN
    assert "shares" in learner.cleared()


def test_practicing_a_passed_concept_counts_as_a_check():
    learner = LearnerModel()
    learn(learner, "shares")
    assert learner.record_lesson_answer("shares", 0.2, T0).standing is Standing.UNPROVEN


# --- skip / move on ---


def test_skip_clears_new_and_learning_concepts_but_never_downgrades():
    learner = LearnerModel()
    learner.record_lesson_answer("learning", 0.5, T0)
    learn(learner, "passed")
    learner.record_check("unproven", 0.1, T0)
    for cid in ("fresh", "learning", "passed", "unproven"):
        learner.skip(cid)
    assert learner.standing("fresh") is Standing.SKIPPED
    assert learner.standing("learning") is Standing.SKIPPED
    assert learner.standing("passed") is Standing.PASSED
    assert learner.standing("unproven") is Standing.UNPROVEN


def test_move_on_makes_a_concept_unproven_unless_passed():
    learner = LearnerModel()
    learner.record_lesson_answer("shares", 0.3, T0)
    learner.move_on("shares")
    assert learner.standing("shares") is Standing.UNPROVEN
    learn(learner, "markets")
    learner.move_on("markets")
    assert learner.standing("markets") is Standing.PASSED


# --- persistence and validation ---


def test_states_can_be_snapshotted_and_restored():
    original = LearnerModel()
    learn(original, "shares")
    original.record_check("markets", 0.2, T0)
    restored = LearnerModel()
    for cid, state in original.states().items():
        restored.restore(cid, state)
    assert restored.states() == original.states()


@pytest.mark.parametrize("score", [-0.1, 1.1])
def test_scores_outside_zero_to_one_are_rejected(score):
    with pytest.raises(ValueError, match="score"):
        LearnerModel().record_lesson_answer("shares", score, T0)
    with pytest.raises(ValueError, match="score"):
        LearnerModel().record_check("shares", score, T0)


@pytest.mark.parametrize(
    "kwargs",
    [
        {"learning_rate": 0},
        {"mastery_threshold": 1.5},
        {"first_review_interval": timedelta(days=90)},
    ],
)
def test_invalid_policies_are_rejected(kwargs):
    with pytest.raises(ValueError):
        MasteryPolicy(**kwargs)


def test_a_missed_retrieval_check_brings_the_review_forward_without_undoing_the_pass():
    learner = LearnerModel()
    learner.record_check("shares", 1.0, T0)
    scheduled = learner.state("shares").next_review

    learner.record_retrieval("shares", 0.9, T0 + timedelta(hours=1))
    assert learner.state("shares").next_review == scheduled  # a pass changes nothing

    later = T0 + timedelta(hours=2)
    learner.record_retrieval("shares", 0.2, later)
    assert learner.standing("shares") is Standing.PASSED
    assert learner.state("shares").next_review == later
