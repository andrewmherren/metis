from app.engine import LearnerModel, NextStep, PickerState, Reason, Standing, pick_next_concept
from app.engine.placement import start_at

from .conftest import T0


def test_passing_a_start_check_passes_the_node_and_skips_its_ancestors(investing):
    learner = LearnerModel()
    start_at(investing, learner, "pe_ratio", 0.9, T0)

    assert learner.standing("pe_ratio") is Standing.PASSED
    for ancestor in ("shares", "markets", "earnings", "price"):
        assert learner.standing(ancestor) is Standing.SKIPPED
    assert learner.standing("diversification") is Standing.NEW  # not an ancestor


def test_failing_a_start_check_still_skips_ancestors_and_teaches_the_node(investing):
    learner = LearnerModel()
    start_at(investing, learner, "pe_ratio", 0.3, T0)

    assert learner.standing("pe_ratio") is Standing.UNPROVEN
    assert learner.standing("price") is Standing.SKIPPED
    step = pick_next_concept(investing, learner, T0, PickerState(focus_concept="pe_ratio"))
    assert step == NextStep("pe_ratio", Reason.CONTINUE)


def test_starting_never_downgrades_passed_ancestors(investing):
    learner = LearnerModel()
    learner.record_check("shares", 1.0, T0)
    start_at(investing, learner, "price", 0.9, T0)
    assert learner.standing("shares") is Standing.PASSED
    assert learner.standing("markets") is Standing.SKIPPED


def test_ancestors_are_transitive(investing):
    assert investing.ancestors_of("pe_ratio") == {"shares", "markets", "earnings", "price"}
    assert investing.ancestors_of("shares") == frozenset()
