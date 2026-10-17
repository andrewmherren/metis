"""Learn anything: when the learner picks a concept, find out only what's needed to teach it.

Instead of testing the learner on the concept they want to learn, probe its uncovered
prerequisites, nearest first, going deeper only where they turn out to be gaps. Then teach
the chosen concept, told which prerequisites are still missing (TECH_SPEC D19).
"""

from collections import deque
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from app.engine.graph import ConceptGraph
from app.engine.learner import LearnerModel

ProbeResults = Mapping[str, bool]  # probed concept -> did the learner know it?


class ProbeStrategy(Protocol):
    def next_probe(
        self, graph: ConceptGraph, learner: LearnerModel, target: str, results: ProbeResults
    ) -> str | None:
        """The next prerequisite to ask about before teaching `target`, or None to start."""
        ...


@dataclass(frozen=True, slots=True)
class FrontierProbe:
    """Ask about the nearest uncovered prerequisite; go deeper only past ones they don't know.

    Covered concepts (passed, skipped, unproven) and known probes stop the search along
    that path, so a learner who has done the groundwork gets no questions at all.
    """

    max_probes: int = 4

    def next_probe(
        self, graph: ConceptGraph, learner: LearnerModel, target: str, results: ProbeResults
    ) -> str | None:
        if len(results) >= self.max_probes:
            return None
        cleared = learner.cleared()
        queue, seen = deque([target]), set()
        while queue:
            node = queue.popleft()
            # Most advanced prerequisite first: it says the most about the learner's level.
            for prereq in sorted(graph.prerequisites_of(node), key=graph.rank, reverse=True):
                if prereq in seen or prereq in cleared:
                    continue
                seen.add(prereq)
                if prereq not in results:
                    return prereq
                if not results[prereq]:
                    queue.append(prereq)  # a gap: see whether its foundations are there
        return None


def probe_strategy(max_probes: int = 4) -> ProbeStrategy:
    return FrontierProbe(max_probes)


def apply_probe(
    graph: ConceptGraph, learner: LearnerModel, concept_id: str, score: float, now: datetime
) -> bool:
    """Record a probe answer. Knowing a concept implies its foundations (assumed, verified
    later); not knowing it changes nothing, since it simply hasn't been learned yet."""
    if score < learner.policy.passing_score:
        return False
    for ancestor in graph.ancestors_of(concept_id):
        learner.skip(ancestor)
    learner.record_check(concept_id, score, now)
    return True


def gaps(graph: ConceptGraph, learner: LearnerModel, target: str) -> list[str]:
    """Prerequisites of `target` (direct or indirect) the learner hasn't covered, in order."""
    cleared = learner.cleared()
    missing = graph.ancestors_of(target) - cleared
    return [cid for cid in graph.order if cid in missing]
