"""Personal priority and path suggestions (TECH_SPEC D24, dev notes #66 and #68).

Each concept has map-level scores (importance: core vs elective; goal relevance: how directly
it serves the learner's topic) and a per-learner adjustment (from assessments). A
`PriorityModel` turns them into one 0-100 priority. At a fork, `suggest` recommends an
option and tags each one, so the learner can see why. Suggestions never block anything and
don't change the engine's ordering.
"""

from collections import deque
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

from app.engine.graph import Concept, ConceptGraph
from app.engine.learner import LearnerModel

ELECTIVE_BELOW = 40  # priority under this is tagged elective
GOAL_RELEVANT = 4  # goal relevance at or above this counts as "your goal"
ESSENTIAL_FROM = 3  # importance at or above this is more than nice-to-know


class PriorityModel(Protocol):
    def priority(self, concept: Concept, adjustment: float) -> float:
        """0-100: how much this concept matters to this learner."""
        ...


@dataclass(frozen=True, slots=True)
class WeightedPriority:
    importance_weight: float = 0.6
    goal_weight: float = 0.4

    def priority(self, concept: Concept, adjustment: float) -> float:
        base = self.importance_weight * concept.importance / 5
        base += self.goal_weight * concept.goal_relevance / 5
        return round(min(100.0, max(0.0, 100 * base * adjustment)), 1)


def priorities(
    graph: ConceptGraph, learner: LearnerModel, model: PriorityModel | None = None
) -> dict[str, float]:
    model = model or WeightedPriority()
    return {c.id: model.priority(c, learner.state(c.id).priority_adjustment) for c in graph}


class RouteTag(StrEnum):
    """Why a branch option stands out (phrased for the learner at the API edge)."""

    MOST_IMPORTANT = "most_important"  # leads to the highest-priority uncovered concept
    SHORTEST_TO_GOAL = "shortest_to_goal"  # fewest steps to a goal-relevant concept
    ELECTIVE = "elective"  # everything it leads to is low priority


@dataclass(frozen=True, slots=True)
class Suggestion:
    concept_id: str  # the recommended option
    target_id: str  # the most important uncovered concept it leads to (may be itself)
    tags: dict[str, tuple[RouteTag, ...]]  # option -> tags


def suggest(
    graph: ConceptGraph,
    learner: LearnerModel,
    options: Sequence[str],
    scores: dict[str, float],
) -> Suggestion:
    """Recommend one of `options` and tag each.

    An option's value is the most important uncovered concept it leads to (itself or
    anything downstream), so a modest first step toward something essential still wins.
    """
    cleared = learner.cleared()
    leads_to = {opt: _best_ahead(graph, opt, cleared, scores) for opt in options}
    goal_steps = {opt: _steps_to_goal(graph, opt, cleared) for opt in options}

    tags: dict[str, list[RouteTag]] = {opt: [] for opt in options}
    best = max(options, key=lambda o: (scores[leads_to[o]], -graph.rank(o)))
    tags[best].append(RouteTag.MOST_IMPORTANT)
    reachable = [o for o in options if goal_steps[o] is not None]
    if reachable:
        nearest = min(reachable, key=lambda o: (goal_steps[o], graph.rank(o)))
        tags[nearest].append(RouteTag.SHORTEST_TO_GOAL)
    for opt in options:
        if scores[leads_to[opt]] < ELECTIVE_BELOW:
            tags[opt].append(RouteTag.ELECTIVE)
    return Suggestion(best, leads_to[best], {opt: tuple(t) for opt, t in tags.items()})


def lessons_to_goal(graph: ConceptGraph, learner: LearnerModel) -> int | None:
    """Fewest lessons until the learner covers an idea that serves their goal.

    That's the nearest goal-relevant concept not yet covered, plus whatever it still needs
    first. None when every goal-relevant concept is already covered (or there are none).
    """
    cleared = learner.cleared()
    costs = [
        len((graph.ancestors_of(c.id) | {c.id}) - cleared)
        for c in graph
        if c.goal_relevance >= GOAL_RELEVANT and c.id not in cleared
    ]
    return min(costs) if costs else None


def recommended_lessons_to_goal(
    graph: ConceptGraph, learner: LearnerModel, scores: dict[str, float]
) -> int | None:
    """Lessons to cover the essentials for the learner's goal (dev note #212).

    The essentials are every goal-relevant concept that's at least "useful" for the subject
    and isn't an elective for this learner (personal priority, so an assessment that found
    they already know one drops it), plus whatever those still need first. None when they're
    all covered.
    """
    cleared = learner.cleared()
    targets = {
        c.id
        for c in graph
        if c.goal_relevance >= GOAL_RELEVANT
        and c.importance >= ESSENTIAL_FROM
        and scores[c.id] >= ELECTIVE_BELOW
        and c.id not in cleared
    }
    needed = targets.union(*(graph.ancestors_of(t) for t in targets)) - cleared
    return len(needed) if targets else None


def _downstream(graph: ConceptGraph, start: str, cleared) -> list[tuple[str, int]]:
    """`start` and everything that builds on it (not yet covered), with distance in steps."""
    seen, queue, found = {start}, deque([(start, 0)]), []
    while queue:
        cid, dist = queue.popleft()
        if cid not in cleared:
            found.append((cid, dist))
        for nxt in graph.dependents_of(cid):
            if nxt not in seen:
                seen.add(nxt)
                queue.append((nxt, dist + 1))
    return found


def _best_ahead(graph: ConceptGraph, start: str, cleared, scores) -> str:
    ahead = _downstream(graph, start, cleared) or [(start, 0)]
    return max(ahead, key=lambda item: (scores[item[0]], -item[1]))[0]


def _steps_to_goal(graph: ConceptGraph, start: str, cleared) -> int | None:
    goals = [
        dist
        for cid, dist in _downstream(graph, start, cleared)
        if graph[cid].goal_relevance >= GOAL_RELEVANT
    ]
    return min(goals) if goals else None
