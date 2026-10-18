"""Personal priority and path suggestions (TECH_SPEC D24)."""

import pytest

from app.engine import (
    Concept,
    ConceptGraph,
    LearnerModel,
    RouteTag,
    WeightedPriority,
    lessons_to_goal,
    priorities,
    recommended_lessons_to_goal,
    suggest,
)

from .conftest import T0


def c(cid, *prereqs, importance=3, goal=3, area="Core"):
    return Concept(
        id=cid,
        title=cid.title(),
        area=area,
        importance=importance,
        goal_relevance=goal,
        prerequisites=frozenset(prereqs),
    )


@pytest.fixture
def fork() -> ConceptGraph:
    """root → a → a_deep (core, the goal)    root → b (elective)"""
    return ConceptGraph(
        [
            c("root", importance=5, goal=2),
            c("a", "root", importance=2, goal=2, area="A"),
            c("a_deep", "a", importance=5, goal=5, area="A"),
            c("b", "root", importance=1, goal=1, area="B"),
        ]
    )


def test_priority_blends_importance_and_goal_and_scales_with_the_learner():
    model = WeightedPriority()
    core = c("x", importance=5, goal=5)
    assert model.priority(core, 1.0) == 100.0
    assert model.priority(core, 0.2) == 20.0  # mostly known already: little value left
    assert model.priority(c("y", importance=1, goal=0), 1.0) == 12.0
    assert model.priority(core, 3.0) == 100.0  # capped


def test_suggestion_prefers_the_option_that_leads_to_the_most_important_idea(fork):
    learner = LearnerModel()
    learner.record_check("root", 1.0, T0)
    result = suggest(fork, learner, ["a", "b"], priorities(fork, learner))

    assert result.concept_id == "a"  # a itself is minor, but it leads to a_deep
    assert result.target_id == "a_deep"
    assert result.tags["a"] == (RouteTag.MOST_IMPORTANT, RouteTag.SHORTEST_TO_GOAL)
    assert result.tags["b"] == (RouteTag.ELECTIVE,)


def test_assessment_adjustments_change_the_suggestion(fork):
    learner = LearnerModel()
    learner.record_check("root", 1.0, T0)
    learner.adjust_priority("a_deep", 0.2)  # they already have most of it
    learner.adjust_priority("a", 0.5)  # and much of the step towards it
    learner.adjust_priority("b", 2.0)  # and they're keen on b
    assert suggest(fork, learner, ["a", "b"], priorities(fork, learner)).concept_id == "b"


def test_adjustments_must_be_sensible():
    with pytest.raises(ValueError):
        LearnerModel().adjust_priority("x", 0.1)
    with pytest.raises(ValueError):
        LearnerModel().adjust_priority("x", 2.5)


def test_lessons_to_goal_counts_the_nearest_goal_idea_and_what_it_still_needs(fork):
    learner = LearnerModel()
    assert lessons_to_goal(fork, learner) == 3  # root, a, a_deep

    learner.record_check("root", 1.0, T0)
    assert lessons_to_goal(fork, learner) == 2

    learner.skip("a")
    learner.skip("a_deep")
    assert lessons_to_goal(fork, learner) is None  # every goal idea is covered


def test_recommended_path_covers_every_essential_goal_idea_and_what_it_needs():
    graph = ConceptGraph(
        [
            c("root", importance=5, goal=2),
            c("a", "root", importance=4, goal=5),
            c("b", "root", importance=4, goal=4),
            c("b_deep", "b", importance=2, goal=4),  # goal-relevant, but nice-to-know
            c("side", "root", importance=2, goal=1),
        ]
    )
    learner = LearnerModel()

    def recommended():
        return recommended_lessons_to_goal(graph, learner, priorities(graph, learner))

    assert recommended() == 3  # root, a, b
    assert lessons_to_goal(graph, learner) == 2  # the nearest: root, a

    learner.adjust_priority("b", 0.2)  # the assessment found they already know most of b
    assert recommended() == 2

    learner.skip("root")
    learner.skip("a")
    assert recommended() is None
