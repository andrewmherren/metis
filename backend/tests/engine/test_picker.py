from datetime import timedelta

from app.engine import LearnerModel, NextStep, Reason, pick_next_concept

from .conftest import T0

DAY = timedelta(days=1)


def master(learner: LearnerModel, *cids: str, now=T0) -> None:
    for cid in cids:
        learner.record_answer(cid, 1.0, now)
        learner.record_answer(cid, 1.0, now)


def test_fresh_learner_starts_at_the_root(investing):
    assert pick_next_concept(investing, LearnerModel(), T0) == NextStep("shares", Reason.NEW)


def test_continues_an_unfinished_concept_before_starting_a_new_one(investing):
    learner = LearnerModel()
    learner.record_answer("shares", 1.0, T0)
    assert pick_next_concept(investing, learner, T0) == NextStep("shares", Reason.CONTINUE)


def test_new_concepts_follow_teaching_order(investing):
    learner = LearnerModel()
    master(learner, "shares")
    # markets and earnings are both unlocked; markets comes first in teaching order
    assert pick_next_concept(investing, learner, T0) == NextStep("markets", Reason.NEW)


def test_never_teaches_a_concept_before_its_prerequisites(investing):
    learner = LearnerModel()
    master(learner, "shares", "markets", "price")
    # pe_ratio still needs earnings, so earnings comes before pe_ratio despite order
    assert pick_next_concept(investing, learner, T0) == NextStep("earnings", Reason.NEW)


def test_weakest_unfinished_concept_comes_first(investing):
    learner = LearnerModel()
    master(learner, "shares")
    learner.record_answer("markets", 1.0, T0)
    learner.record_answer("earnings", 0.2, T0)
    assert pick_next_concept(investing, learner, T0) == NextStep("earnings", Reason.CONTINUE)


def test_due_review_comes_before_unfinished_work(investing):
    learner = LearnerModel()
    master(learner, "shares")
    learner.record_answer("markets", 0.5, T0)
    assert pick_next_concept(investing, learner, T0 + DAY) == NextStep("shares", Reason.REVIEW)


def test_most_overdue_review_comes_first(investing):
    learner = LearnerModel()
    master(learner, "shares", now=T0 + DAY)
    master(learner, "markets", now=T0)  # mastered earlier, so due earlier
    assert pick_next_concept(investing, learner, T0 + 3 * DAY) == NextStep("markets", Reason.REVIEW)


def test_failed_review_relocks_dependents_until_relearned(investing):
    learner = LearnerModel()
    master(learner, "shares", "markets")
    learner.record_answer("shares", 0.0, T0 + DAY)  # fails review of a prerequisite

    # markets is also due for review, but its foundation must be relearned first
    assert learner.is_due_for_review("markets", T0 + DAY)
    assert pick_next_concept(investing, learner, T0 + DAY) == NextStep("shares", Reason.CONTINUE)

    learner.record_answer("shares", 1.0, T0 + DAY)
    learner.record_answer("shares", 1.0, T0 + DAY)
    assert pick_next_concept(investing, learner, T0 + DAY) == NextStep("markets", Reason.REVIEW)


def test_returns_none_when_everything_is_mastered_and_nothing_is_due(investing):
    learner = LearnerModel()
    master(learner, *investing.order)
    assert pick_next_concept(investing, learner, T0) is None


def test_placement_lets_a_learner_skip_what_they_know(investing):
    learner = LearnerModel()
    learner.seed("shares", 0.9, T0)
    learner.seed("markets", 0.9, T0)
    assert pick_next_concept(investing, learner, T0) == NextStep("earnings", Reason.NEW)


def test_simulated_learner_covers_the_curriculum_in_prerequisite_order(investing):
    """A learner who answers everything correctly walks the whole graph without skipping ahead."""
    learner = LearnerModel()
    now = T0
    introduced: list[str] = []

    for _ in range(100):
        step = pick_next_concept(investing, learner, now)
        if step is None:
            break
        if step.reason is Reason.NEW:
            assert investing.prerequisites_of(step.concept_id) <= learner.mastered()
            introduced.append(step.concept_id)
        learner.record_answer(step.concept_id, 1.0, now)
        now += timedelta(minutes=10)

    assert step is None, "picker never finished"
    assert introduced == list(investing.order)

    # A day later, reviews come due before anything else.
    assert pick_next_concept(investing, learner, now + DAY).reason is Reason.REVIEW
