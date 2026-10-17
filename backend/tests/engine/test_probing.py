"""Learn anything: probe only the prerequisites needed to pitch the learner's pick.

investing: shares → markets → price → pe_ratio; shares → earnings → pe_ratio;
           price → diversification
"""

from app.engine import FrontierProbe, LearnerModel, Standing, apply_probe, gaps

from .conftest import T0

PROBE = FrontierProbe(max_probes=4)


def learn(learner: LearnerModel, *cids: str) -> None:
    for cid in cids:
        learner.record_check(cid, 1.0, T0)


def test_no_questions_when_the_groundwork_is_done(investing):
    learner = LearnerModel()
    learn(learner, "shares", "markets")
    assert PROBE.next_probe(investing, learner, "price", {}) is None
    assert gaps(investing, learner, "price") == []


def test_asks_about_the_nearest_uncovered_prerequisite_first(investing):
    learner = LearnerModel()
    learn(learner, "shares", "markets")
    # Like skipping from addition straight to division: only the missing step is asked about.
    assert PROBE.next_probe(investing, learner, "pe_ratio", {}) == "price"
    assert PROBE.next_probe(investing, learner, "pe_ratio", {"price": True}) == "earnings"


def test_a_known_prerequisite_stops_the_search_along_that_path(investing):
    learner = LearnerModel()
    results = {"price": True, "earnings": True}
    assert PROBE.next_probe(investing, learner, "pe_ratio", results) is None


def test_an_unknown_prerequisite_leads_to_its_own_foundations(investing):
    learner = LearnerModel()
    results = {"price": False, "earnings": True}
    assert PROBE.next_probe(investing, learner, "pe_ratio", results) == "markets"
    results = {"price": False, "earnings": True, "markets": False}
    assert PROBE.next_probe(investing, learner, "pe_ratio", results) == "shares"


def test_probing_stops_at_the_budget(investing):
    learner = LearnerModel()
    results = {"price": False, "earnings": False}
    assert FrontierProbe(max_probes=2).next_probe(investing, learner, "pe_ratio", results) is None


def test_a_passed_probe_is_learned_and_its_foundations_assumed(investing):
    learner = LearnerModel()
    assert apply_probe(investing, learner, "price", 0.9, T0)
    assert learner.standing("price") is Standing.PASSED
    assert learner.standing("markets") is Standing.SKIPPED
    assert learner.standing("shares") is Standing.SKIPPED
    assert learner.standing("earnings") is Standing.NEW  # not a foundation of price


def test_a_failed_probe_changes_nothing(investing):
    learner = LearnerModel()
    assert not apply_probe(investing, learner, "price", 0.3, T0)
    assert learner.states() == {}


def test_gaps_are_the_uncovered_prerequisites_in_teaching_order(investing):
    learner = LearnerModel()
    learn(learner, "shares")
    assert gaps(investing, learner, "pe_ratio") == ["markets", "earnings", "price"]
