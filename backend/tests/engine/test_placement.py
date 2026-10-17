from app.engine import LearnerModel, Standing, place

from .conftest import T0


def test_known_concepts_and_their_foundations_are_skipped(investing):
    learner = LearnerModel()
    changed = place(investing, learner, ["price"])
    assert changed == ["shares", "markets", "price"]
    assert {learner.standing(c) for c in changed} == {Standing.SKIPPED}
    assert learner.standing("earnings") is Standing.NEW


def test_placement_never_downgrades_and_ignores_unknown_ids(investing):
    learner = LearnerModel()
    learner.record_check("shares", 1.0, T0)
    assert place(investing, learner, ["markets", "not_a_concept"]) == ["markets"]
    assert learner.standing("shares") is Standing.PASSED
