from datetime import datetime, timedelta
from typing import Any

import pytest

from app.engine import (
    AllAtOnce,
    BetweenLessons,
    Choice,
    ConceptState,
    EveryForkPolicy,
    EveryNthLesson,
    EveryNthOrWhenTiring,
    LearnerModel,
    NamedBranchPolicy,
    NextStep,
    PathContext,
    PathPolicies,
    PickerState,
    Reason,
    Rest,
    Standing,
    Zone,
    apply_probe,
    peek_after,
    pick_next_concept,
)

from .conftest import T0

DAY = timedelta(days=1)
MONTH = 30 * DAY  # long enough for any first review to be due
FORK = EveryForkPolicy()


def learn(learner: LearnerModel, *cids: str, now=T0) -> None:
    for cid in cids:
        learner.record_lesson_answer(cid, 1.0, now)
        learner.record_lesson_answer(cid, 1.0, now)


def pick(graph, learner, now: datetime = T0, **state: Any) -> Any:
    """pick_next_concept with picker state and policies as keyword arguments."""
    policy = state.pop("policy", None)
    cadence = state.pop("cadence", None)
    reviews = state.pop("reviews", None)
    policies = PathPolicies(
        branch=policy or NamedBranchPolicy(),
        cadence=cadence or EveryNthLesson(),
        reviews=reviews or BetweenLessons(),
    )
    return pick_next_concept(graph, learner, now, PickerState(**state), policies)


def test_fresh_learner_starts_at_the_root(investing):
    assert pick(investing, LearnerModel()) == NextStep("shares", Reason.NEW)


def test_continues_an_unfinished_concept_before_starting_a_new_one(investing):
    learner = LearnerModel()
    learner.record_lesson_answer("shares", 1.0, T0)
    assert pick(investing, learner) == NextStep("shares", Reason.CONTINUE)


def test_weakest_unfinished_concept_comes_first(investing):
    learner = LearnerModel()
    learn(learner, "shares")
    learner.record_lesson_answer("markets", 1.0, T0)
    learner.record_lesson_answer("earnings", 0.2, T0)
    assert pick(investing, learner) == NextStep("earnings", Reason.CONTINUE)


def test_never_teaches_a_concept_before_its_prerequisites_are_cleared(investing):
    learner = LearnerModel()
    learn(learner, "shares", "markets", "price")
    step = pick(investing, learner, policy=FORK, path=PathContext(last_concept="earnings"))
    assert step == Choice(("earnings", "diversification"))  # pe_ratio still needs earnings


# --- branch policies ---


def test_named_branches_ask_when_new_material_spans_areas(investing):
    learner = LearnerModel()
    learn(learner, "shares")
    assert pick(investing, learner) == Choice(("markets", "earnings"))


def test_named_branches_stay_in_the_chosen_area(investing):
    learner = LearnerModel()
    learn(learner, "shares")
    step = pick(investing, learner, path=PathContext(focus_area="Valuation"))
    assert step == NextStep("earnings", Reason.NEW)


def test_named_branches_do_not_ask_within_a_single_area(investing):
    learner = LearnerModel()
    assert pick(investing, learner) == NextStep("shares", Reason.NEW)


def test_every_fork_follows_a_single_path(investing):
    learner = LearnerModel()
    learn(learner, "shares", "markets")
    step = pick(investing, learner, policy=FORK, path=PathContext(last_concept="markets"))
    assert step == NextStep("price", Reason.NEW)


def test_every_fork_asks_when_the_path_splits(investing):
    learner = LearnerModel()
    learn(learner, "shares")
    step = pick(investing, learner, policy=FORK, path=PathContext(last_concept="shares"))
    assert step == Choice(("markets", "earnings"))


# --- focus (learner clicked a node or chose an option) ---


def test_focus_concept_comes_first_until_passed(investing):
    learner = LearnerModel()
    learn(learner, "shares")
    assert pick(investing, learner, focus_concept="earnings") == NextStep("earnings", Reason.NEW)
    learner.record_lesson_answer("earnings", 0.5, T0)
    assert pick(investing, learner, focus_concept="earnings") == NextStep(
        "earnings", Reason.CONTINUE
    )
    learn(learner, "earnings")
    assert pick(investing, learner, focus_concept="earnings") == NextStep("markets", Reason.NEW)


def test_locked_focus_probes_prerequisites_then_is_taught_anyway(investing):
    learner = LearnerModel()
    step = pick(investing, learner, focus_concept="pe_ratio")
    assert step == NextStep("price", Reason.PROBE)

    # Probes answered (known or not), the learner's pick is taught next regardless.
    results = {"price": False, "markets": False, "shares": False, "earnings": False}
    step = pick(investing, learner, focus_concept="pe_ratio", probe_results=results)
    assert step == NextStep("pe_ratio", Reason.NEW)


# --- reviews and verification ---


def test_due_review_comes_before_unfinished_work_after_a_lesson(investing):
    learner = LearnerModel()
    learn(learner, "shares")
    learner.record_lesson_answer("markets", 0.5, T0)
    later = T0 + MONTH
    assert pick(investing, learner, later, last_reason=Reason.NEW) == NextStep(
        "shares", Reason.REVIEW
    )


def test_the_review_likeliest_forgotten_comes_first(investing):
    learner = LearnerModel()
    learn(learner, "shares", now=T0 + DAY)
    learn(learner, "markets", now=T0)  # a day longer without a review
    assert pick(investing, learner, T0 + MONTH) == NextStep("markets", Reason.REVIEW)


def test_skipped_concepts_are_verified_every_nth_lesson_foundations_first(investing):
    learner = LearnerModel()
    apply_probe(investing, learner, "pe_ratio", 0.9, T0)
    cadence = EveryNthLesson(3)

    assert pick(investing, learner, lessons_since_verification=2, cadence=cadence).reason is not (
        Reason.VERIFY
    )
    assert pick(investing, learner, lessons_since_verification=3, cadence=cadence) == NextStep(
        "shares", Reason.VERIFY
    )


def test_passing_verification_turns_a_skipped_concept_passed(investing):
    learner = LearnerModel()
    apply_probe(investing, learner, "pe_ratio", 0.9, T0)
    learner.record_check("shares", 0.8, T0)
    assert learner.standing("shares") is Standing.PASSED
    step = pick(investing, learner, lessons_since_verification=5)
    assert step == NextStep("markets", Reason.VERIFY)


def test_rests_until_the_next_review_once_everything_is_learned(investing):
    learner = LearnerModel()
    learn(learner, *investing.order)
    soonest = min(learner.state(c).next_review for c in investing.order)  # type: ignore[type-var]
    assert pick(investing, learner) == Rest(limit_reached=False, next_review=soonest)


def test_returns_none_when_nothing_is_left_now_or_later(investing):
    learner = LearnerModel()
    for cid in investing.order:  # passed, with no review schedule (as before reviews existed)
        learner.restore(cid, ConceptState(standing=Standing.PASSED))
    assert pick(investing, learner) is None


def test_simulated_learner_covers_the_curriculum_in_prerequisite_order(investing):
    """A strong learner who always takes the first option walks the whole graph in order."""
    learner = LearnerModel()
    now = T0
    introduced: list[str] = []
    focus = None
    step: Any = "not picked yet"

    for _ in range(100):
        step = pick(investing, learner, now, focus_concept=focus)
        if step is None or isinstance(step, Rest):
            break
        if isinstance(step, Choice):
            focus = step.options[0]
            continue
        if step.reason is Reason.NEW:
            assert investing.prerequisites_of(step.concept_id) <= learner.cleared()
            introduced.append(step.concept_id)
        learner.record_lesson_answer(step.concept_id, 1.0, now)
        now += timedelta(minutes=10)

    assert isinstance(step, Rest), "picker never finished"
    assert sorted(introduced) == sorted(investing.order)
    for cid in introduced:
        for prereq in investing.prerequisites_of(cid):
            assert introduced.index(prereq) < introduced.index(cid)


def test_unverified_concepts_are_checked_once_nothing_else_is_left(investing):
    learner = LearnerModel()
    apply_probe(investing, learner, "pe_ratio", 0.9, T0)
    learn(learner, "diversification")
    assert pick(investing, learner, lessons_since_verification=0) == NextStep(
        "shares", Reason.VERIFY
    )


def test_named_branches_fall_back_to_forks_when_the_map_has_no_branches():
    from app.engine import ConceptGraph

    from .conftest import concept

    flat = ConceptGraph(
        [concept("a", area="Core"), concept("b", "a", area="Core"), concept("c", "a", area="Core")]
    )
    learner = LearnerModel()
    learn(learner, "a")
    assert pick(flat, learner, path=PathContext(last_concept="a")) == Choice(("b", "c"))


# --- previewing what comes next (TECH_SPEC D25) ---


def test_peek_shows_what_follows_a_lesson_without_changing_anything(investing):
    learner = LearnerModel()
    learner.record_lesson_answer("shares", 0.5, T0)  # still learning it

    step = peek_after(investing, learner, T0, "shares", PickerState(), PathPolicies(FORK))

    assert step == Choice(("markets", "earnings"))  # as if they'd moved on from shares
    assert learner.standing("shares") is Standing.LEARNING


def test_peek_counts_the_lesson_being_left_toward_verification(investing):
    learner = LearnerModel()
    learner.skip("shares")
    learn(learner, "markets")
    state = PickerState(lessons_since_verification=2)

    step = peek_after(
        investing, learner, T0, "markets", state, PathPolicies(cadence=EveryNthLesson(3))
    )

    assert step == NextStep("shares", Reason.VERIFY)


def test_peek_ends_the_focus_on_the_concept_being_left(investing):
    learner = LearnerModel()
    learn(learner, "shares", "markets", "price")
    state = PickerState(focus_concept="diversification")

    step = peek_after(investing, learner, T0, "diversification", state, PathPolicies(FORK))

    assert step == NextStep("earnings", Reason.NEW)


# --- early reviews (TECH_SPEC D26, D73) ---


def test_a_retrieval_check_is_woven_in_every_few_lessons(investing):
    learner = LearnerModel()
    learn(learner, "shares")
    learn(learner, "markets", now=T0 + DAY / 2)  # shares' review is due first
    state: dict[str, Any] = dict(path=PathContext(last_concept="markets"), policy=FORK)

    assert pick(investing, learner, lessons_since_retrieval=3, **state).reason is Reason.NEW
    step = pick(investing, learner, lessons_since_retrieval=4, **state)
    assert step == NextStep("shares", Reason.RETRIEVAL)  # closest to its review


def test_a_tiring_learner_gets_a_retrieval_check_sooner_but_not_back_to_back(investing):
    learner = LearnerModel()
    learn(learner, "shares", "markets")
    state: dict[str, Any] = dict(
        path=PathContext(last_concept="markets"), policy=FORK, load_zone=Zone.YELLOW
    )

    assert pick(investing, learner, lessons_since_retrieval=2, **state).reason is (Reason.RETRIEVAL)
    assert pick(investing, learner, lessons_since_retrieval=1, **state).reason is Reason.NEW


def test_never_a_retrieval_check_on_what_was_just_learned(investing):
    learner = LearnerModel()
    learn(learner, "shares")
    step = pick(
        investing,
        learner,
        lessons_since_retrieval=9,
        path=PathContext(last_concept="shares"),
        policy=FORK,
    )
    assert step == Choice(("markets", "earnings"))  # on to new material instead


def test_retrieval_policy_validates():
    with pytest.raises(ValueError):
        EveryNthOrWhenTiring(n=0)


def test_an_early_review_never_comes_while_a_review_is_due(investing):
    learner = LearnerModel()
    learn(learner, "shares", "markets")
    step = pick(
        investing,
        learner,
        T0 + MONTH,
        lessons_since_retrieval=9,
        path=PathContext(last_concept="markets"),
        policy=FORK,
    )
    assert step.reason is Reason.REVIEW  # the due review, not an early one on top


# --- spreading due reviews (TECH_SPEC D73) ---


def is_review(step: Any) -> bool:
    return isinstance(step, NextStep) and step.reason in (Reason.REVIEW, Reason.RETRIEVAL)


def due_tomorrow_learner() -> LearnerModel:
    """Shares and markets learned, both due; price and earnings ready to learn."""
    learner = LearnerModel()
    learn(learner, "shares", "markets")
    return learner


def test_between_lessons_a_review_follows_a_lesson_and_a_lesson_follows_a_review(investing):
    learner = due_tomorrow_learner()
    after_lesson = pick(investing, learner, T0 + MONTH, last_reason=Reason.NEW, policy=FORK)
    assert after_lesson.reason is Reason.REVIEW
    after_review = pick(investing, learner, T0 + MONTH, last_reason=Reason.REVIEW, policy=FORK)
    assert not is_review(after_review)


def test_between_lessons_reviews_run_back_to_back_when_no_lesson_is_waiting(investing):
    learner = LearnerModel()
    learn(learner, *investing.order)
    step = pick(investing, learner, T0 + MONTH, last_reason=Reason.REVIEW)
    assert step.reason is Reason.REVIEW


def test_all_at_once_reviews_come_back_to_back(investing):
    learner = due_tomorrow_learner()
    step = pick(investing, learner, T0 + MONTH, last_reason=Reason.REVIEW, reviews=AllAtOnce(5))
    assert step.reason is Reason.REVIEW


def test_after_the_daily_limit_lessons_carry_on_without_reviews(investing):
    learner = due_tomorrow_learner()
    step = pick(
        investing, learner, T0 + MONTH, last_reason=Reason.NEW, reviews_today=5, policy=FORK
    )
    assert not is_review(step)


def test_after_the_daily_limit_with_nothing_to_learn_the_course_rests(investing):
    learner = LearnerModel()
    learn(learner, *investing.order)
    step = pick(investing, learner, T0 + MONTH, reviews_today=3, reviews=BetweenLessons(3))
    assert step == Rest(limit_reached=True, next_review=None)


def test_no_limit_means_no_rest_while_reviews_are_due(investing):
    learner = LearnerModel()
    learn(learner, *investing.order)
    step = pick(investing, learner, T0 + MONTH, reviews_today=50, reviews=BetweenLessons(None))
    assert step.reason is Reason.REVIEW


def test_early_reviews_count_toward_the_limit_too(investing):
    learner = LearnerModel()
    learn(learner, "shares", "markets")
    step = pick(
        investing,
        learner,
        lessons_since_retrieval=9,
        reviews_today=5,
        path=PathContext(last_concept="markets"),
        policy=FORK,
    )
    assert not is_review(step)  # new material, no early review


def test_a_review_held_back_yesterday_comes_before_one_first_due_today(investing):
    learner = LearnerModel()
    learner.record_check("shares", 0.8, T0)
    learner.record_check("markets", 0.8, T0 + DAY)
    shares_due = learner.state("shares").next_review
    markets_due = learner.state("markets").next_review
    assert shares_due is not None and markets_due is not None
    today = markets_due  # shares has been due a day longer
    assert pick(investing, learner, today) == NextStep("shares", Reason.REVIEW)


def test_review_distributions_validate_their_limit():
    with pytest.raises(ValueError):
        BetweenLessons(0)
