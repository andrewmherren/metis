"""Concept graph: concepts plus prerequisite edges, validated as a DAG on construction."""

import heapq
from collections.abc import Iterable, Iterator
from dataclasses import dataclass


class GraphError(ValueError):
    """The concept graph is malformed (duplicate ids, unknown prerequisites, or cycles)."""


@dataclass(frozen=True, slots=True)
class Concept:
    id: str
    title: str
    summary: str = ""
    why_it_matters: str = ""  # shown for "on the horizon" concepts the learner can't reach yet
    area: str = ""  # named branch of the curriculum (e.g. "Valuation"); see BranchPolicy
    importance: int = 3  # 1 (elective) .. 5 (core to a well-rounded understanding)
    goal_relevance: int = 3  # 0 .. 5: how directly it serves the topic the learner asked about
    prerequisites: frozenset[str] = frozenset()


class ConceptGraph:
    """Immutable prerequisite graph.

    LLM-generated graphs can be wrong, so construction rejects anything that isn't a valid DAG
    rather than letting a cycle silently make concepts unreachable.
    """

    def __init__(self, concepts: Iterable[Concept]) -> None:
        self._concepts: dict[str, Concept] = {}
        for concept in concepts:
            if concept.id in self._concepts:
                raise GraphError(f"Duplicate concept id: {concept.id!r}")
            if concept.id in concept.prerequisites:
                raise GraphError(f"Concept {concept.id!r} lists itself as a prerequisite")
            self._concepts[concept.id] = concept

        for concept in self._concepts.values():
            unknown = concept.prerequisites - self._concepts.keys()
            if unknown:
                raise GraphError(
                    f"Concept {concept.id!r} has unknown prerequisites: {sorted(unknown)}"
                )

        dependents: dict[str, set[str]] = {cid: set() for cid in self._concepts}
        for concept in self._concepts.values():
            for prereq in concept.prerequisites:
                dependents[prereq].add(concept.id)
        self._dependents = {cid: frozenset(ids) for cid, ids in dependents.items()}

        self._order = self._topological_order()
        self._rank = {cid: i for i, cid in enumerate(self._order)}

    def _topological_order(self) -> tuple[str, ...]:
        # Kahn's algorithm. Ties are broken by the order concepts were given in (the author's
        # suggested teaching order), so the result is deterministic and pedagogically sensible.
        input_index = {cid: i for i, cid in enumerate(self._concepts)}
        remaining = {cid: len(c.prerequisites) for cid, c in self._concepts.items()}
        ready = [(input_index[cid], cid) for cid, n in remaining.items() if n == 0]
        heapq.heapify(ready)

        order: list[str] = []
        while ready:
            _, cid = heapq.heappop(ready)
            order.append(cid)
            for dependent in self._dependents[cid]:
                remaining[dependent] -= 1
                if remaining[dependent] == 0:
                    heapq.heappush(ready, (input_index[dependent], dependent))

        if len(order) != len(self._concepts):
            stuck = sorted(cid for cid, n in remaining.items() if n > 0)
            raise GraphError(f"Prerequisite cycle involving: {stuck}")
        return tuple(order)

    def __len__(self) -> int:
        return len(self._concepts)

    def __contains__(self, concept_id: object) -> bool:
        return concept_id in self._concepts

    def __getitem__(self, concept_id: str) -> Concept:
        return self._concepts[concept_id]

    def __iter__(self) -> Iterator[Concept]:
        """Concepts in teaching order (topological)."""
        return (self._concepts[cid] for cid in self._order)

    @property
    def order(self) -> tuple[str, ...]:
        """Concept ids in teaching order: every concept comes after all its prerequisites."""
        return self._order

    def rank(self, concept_id: str) -> int:
        """Position in teaching order; used as a stable tie-breaker."""
        return self._rank[concept_id]

    def prerequisites_of(self, concept_id: str) -> frozenset[str]:
        return self._concepts[concept_id].prerequisites

    def dependents_of(self, concept_id: str) -> frozenset[str]:
        """Concepts that directly require this one (what learning it unlocks)."""
        return self._dependents[concept_id]

    def is_unlocked(self, concept_id: str, cleared: frozenset[str] | set[str]) -> bool:
        """True when every prerequisite is in `cleared`."""
        return self.prerequisites_of(concept_id) <= cleared

    def ancestors_of(self, concept_id: str) -> frozenset[str]:
        """Every concept this one depends on, directly or indirectly."""
        seen: set[str] = set()
        stack = list(self.prerequisites_of(concept_id))
        while stack:
            cid = stack.pop()
            if cid not in seen:
                seen.add(cid)
                stack.extend(self.prerequisites_of(cid))
        return frozenset(seen)
