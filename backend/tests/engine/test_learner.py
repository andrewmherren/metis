from datetime import timedelta

import pytest

from app.engine import FsrsScheduler, Grade, GradeBands, LearnerModel, MasteryPolicy, Standing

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


def test_passing_schedules_the_first_review_by_how_well_it_went():
    learner = LearnerModel()
    learn(learner, "shares")  # two answers at 1.0: easy
    due = FsrsScheduler().remember(None, Grade.EASY, T0).due
    assert learner.state("shares").next_review == due
    assert not learner.is_due_for_review("shares", due - timedelta(seconds=1))
    assert learner.is_due_for_review("shares", due)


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


def test_a_stronger_answer_puts_the_next_review_further_out():
    gaps = []
    for score in (0.7, 0.8, 1.0):  # hard, good, easy
        due = LearnerModel().record_check("shares", score, T0).next_review
        assert due is not None
        gaps.append(due - T0)
    assert gaps == sorted(gaps) and len(set(gaps)) == 3


def test_each_remembered_review_comes_back_later_than_the_last():
    learner = LearnerModel()
    learner.record_check("shares", 0.8, T0)
    gaps = []
    for _ in range(4):
        now = learner.state("shares").next_review
        assert now is not None
        due = learner.record_check("shares", 0.8, now).next_review
        assert due is not None
        gaps.append(due - now)
    assert gaps == sorted(gaps) and gaps[0] < gaps[-1]
    assert gaps[-1] <= timedelta(days=FsrsScheduler().maximum_interval_days)


def test_failed_review_becomes_unproven_and_its_memory_takes_the_lapse():
    learner = LearnerModel()
    learner.record_check("shares", 0.8, T0)
    due = learner.state("shares").next_review
    assert due is not None
    state = learner.record_check("shares", 0.0, due)
    assert state.standing is Standing.UNPROVEN
    assert "shares" in learner.cleared()
    assert state.next_review is None  # no reviews while "keep practicing": verification
    assert state.memory is not None and state.memory.last_review == due

    passed_again = learner.record_check("shares", 0.8, due + DAY).next_review
    fresh = LearnerModel().record_check("other", 0.8, due + DAY).next_review
    assert passed_again is not None and fresh is not None
    assert passed_again - (due + DAY) <= fresh - (due + DAY)  # a lapse isn't forgotten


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
    ],
)
def test_invalid_policies_are_rejected(kwargs):
    with pytest.raises(ValueError):
        MasteryPolicy(**kwargs)


def test_the_check_pass_mark_is_the_lowest_review_grade():
    policy = MasteryPolicy(grades=GradeBands(hard=0.6, good=0.8, easy=0.95))
    assert policy.passing_score == 0.6
    assert LearnerModel(policy).record_check("shares", 0.65, T0).standing is Standing.PASSED


def test_an_early_review_counts_as_a_review_but_a_miss_never_undoes_the_pass():
    learner = LearnerModel()
    learner.record_check("shares", 0.8, T0)
    scheduled = learner.state("shares").next_review
    assert scheduled is not None

    early = T0 + timedelta(hours=20)
    learner.record_early_review("shares", 0.9, early)
    passed_due = learner.state("shares").next_review
    assert passed_due is not None and passed_due > scheduled  # it counted as a review

    missed = LearnerModel()
    missed.record_check("shares", 0.8, T0)
    missed.record_early_review("shares", 0.2, early)
    assert missed.standing("shares") is Standing.PASSED  # tired, not forgotten
    missed_due = missed.state("shares").next_review
    assert missed_due is not None and missed_due < passed_due  # but it comes back sooner


def test_an_early_review_of_something_not_learned_changes_no_schedule():
    learner = LearnerModel()
    state = learner.record_early_review("shares", 0.9, T0)
    assert (state.standing, state.memory, state.attempts) == (Standing.NEW, None, 1)


def test_confirming_a_skipped_concept_schedules_its_first_review():
    learner = LearnerModel()
    learner.skip("shares")
    assert learner.confirm("shares", T0)
    assert learner.state("shares").next_review == FsrsScheduler().remember(None, Grade.GOOD, T0).due
    assert not learner.confirm("shares", T0)  # only skipped ones


def test_recall_fades_after_a_review_and_is_certain_without_a_memory():
    learner = LearnerModel()
    assert learner.recall("shares", T0) == 1.0
    learner.record_check("shares", 0.8, T0)
    assert learner.recall("shares", T0 + 30 * DAY) < learner.recall("shares", T0 + DAY)
