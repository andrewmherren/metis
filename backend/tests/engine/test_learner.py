from datetime import timedelta

import pytest

from app.engine import LearnerModel, MasteryPolicy

from .conftest import T0

DAY = timedelta(days=1)


def master(learner: LearnerModel, cid: str, now=T0) -> None:
    learner.record_answer(cid, 1.0, now)
    learner.record_answer(cid, 1.0, now)
    assert learner.is_mastered(cid)


def test_unseen_concept_has_default_state():
    state = LearnerModel().state("anything")
    assert state.mastery == 0.0
    assert state.attempts == 0
    assert state.next_review is None


def test_mastery_needs_two_strong_answers_not_one():
    learner = LearnerModel()
    learner.record_answer("shares", 1.0, T0)
    assert learner.state("shares").mastery == pytest.approx(0.6)
    assert not learner.is_mastered("shares")

    learner.record_answer("shares", 1.0, T0)
    assert learner.state("shares").mastery == pytest.approx(0.84)
    assert learner.is_mastered("shares")
    assert learner.mastered() == {"shares"}


def test_weak_answers_keep_mastery_below_threshold():
    learner = LearnerModel()
    for _ in range(10):
        learner.record_answer("shares", 0.5, T0)
    assert learner.state("shares").attempts == 10
    assert not learner.is_mastered("shares")


def test_record_answer_tracks_attempts_and_last_seen():
    learner = LearnerModel()
    state = learner.record_answer("shares", 0.3, T0 + DAY)
    assert state.attempts == 1
    assert state.last_seen == T0 + DAY


def test_newly_mastered_concept_is_scheduled_for_first_review():
    learner = LearnerModel()
    master(learner, "shares")
    assert learner.state("shares").next_review == T0 + DAY
    assert not learner.is_due_for_review("shares", T0 + DAY - timedelta(seconds=1))
    assert learner.is_due_for_review("shares", T0 + DAY)


def test_passed_reviews_double_the_interval_up_to_the_cap():
    policy = MasteryPolicy(max_review_interval=timedelta(days=5))
    learner = LearnerModel(policy)
    master(learner, "shares")

    now = T0
    intervals = []
    for _ in range(4):
        now = learner.state("shares").next_review
        intervals.append(learner.record_answer("shares", 1.0, now).review_interval)
    assert intervals == [2 * DAY, 4 * DAY, 5 * DAY, 5 * DAY]


def test_failed_review_sends_concept_back_to_learning():
    learner = LearnerModel()
    master(learner, "shares")
    state = learner.record_answer("shares", 0.0, T0 + DAY)
    assert not learner.is_mastered("shares")
    assert state.next_review is None
    assert state.review_interval is None


def test_shaky_review_that_stays_mastered_restarts_the_interval():
    learner = LearnerModel()
    for _ in range(5):
        learner.record_answer("shares", 1.0, T0)
    learner.record_answer("shares", 1.0, T0 + DAY)  # passed review → 2 days
    state = learner.record_answer("shares", 0.68, T0 + 3 * DAY)  # below passing, still mastered
    assert learner.is_mastered("shares")
    assert state.review_interval == DAY


def test_seed_sets_placement_estimate_without_counting_an_attempt():
    learner = LearnerModel()
    learner.seed("shares", 0.9, T0)
    learner.seed("markets", 0.4, T0)
    assert learner.state("shares").attempts == 0
    assert learner.is_mastered("shares")
    assert learner.state("shares").next_review == T0 + DAY
    assert not learner.is_mastered("markets")


@pytest.mark.parametrize("score", [-0.1, 1.1])
def test_scores_outside_zero_to_one_are_rejected(score):
    with pytest.raises(ValueError, match="score"):
        LearnerModel().record_answer("shares", score, T0)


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


def test_states_can_be_snapshotted_and_restored():
    original = LearnerModel()
    master(original, "shares")
    original.record_answer("markets", 0.5, T0)

    restored = LearnerModel()
    for cid, state in original.states().items():
        restored.restore(cid, state)

    assert restored.states() == original.states()
    assert restored.mastered() == {"shares"}
    assert restored.is_due_for_review("shares", T0 + DAY)


def test_two_realistic_strong_answers_master_but_two_mostly_right_ones_do_not():
    learner = LearnerModel()
    learner.record_answer("strong", 0.9, T0)
    learner.record_answer("strong", 0.9, T0)
    learner.record_answer("ok", 0.7, T0)
    learner.record_answer("ok", 0.7, T0)
    assert learner.is_mastered("strong")
    assert not learner.is_mastered("ok")
