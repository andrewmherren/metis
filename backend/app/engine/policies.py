"""Swappable learning-path policies (TECH_SPEC D17). Each is a Protocol with alternatives,
chosen per curriculum through the factories at the bottom."""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal, Protocol

from app.engine.graph import ConceptGraph
from app.engine.load import Zone


@dataclass(frozen=True, slots=True)
class Choice:
    """Ask the learner which way to go. `options` are concept ids, in teaching order."""

    options: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class PathContext:
    focus_area: str | None = None  # the branch the learner chose (NamedBranchPolicy)
    last_concept: str | None = None  # most recently studied concept (EveryForkPolicy)


# --- branch choice ---


class BranchPolicy(Protocol):
    def choose(
        self, graph: ConceptGraph, candidates: Sequence[str], context: PathContext
    ) -> str | Choice:
        """Pick one of the new, unlocked `candidates` (teaching order), or ask the learner."""
        ...


class NamedBranchPolicy:
    """Stay in the chosen area; ask only when new material spans several areas.

    Branch names come from the model. If a map has no real branches (one area for
    everything, e.g. a map made before areas existed), fall back to asking at forks so the
    learner still gets a say.
    """

    def choose(
        self, graph: ConceptGraph, candidates: Sequence[str], context: PathContext
    ) -> str | Choice:
        if len({concept.area for concept in graph}) < 2:
            return EveryForkPolicy().choose(graph, candidates, context)
        in_focus = [c for c in candidates if graph[c].area == context.focus_area]
        if in_focus:
            return in_focus[0]
        first_per_area: dict[str, str] = {}
        for cid in candidates:
            first_per_area.setdefault(graph[cid].area, cid)
        if len(first_per_area) == 1:
            return candidates[0]
        return Choice(tuple(first_per_area.values()))


class EveryForkPolicy:
    """Follow the current path; ask whenever it forks (or ends with several ways to go)."""

    def choose(
        self, graph: ConceptGraph, candidates: Sequence[str], context: PathContext
    ) -> str | Choice:
        last = context.last_concept
        if last is not None and last in graph:
            following = graph.dependents_of(last)
            on_path = [c for c in candidates if c in following]
            if len(on_path) == 1:
                return on_path[0]
            if len(on_path) > 1:
                return Choice(tuple(on_path))
        if len(candidates) == 1:
            return candidates[0]
        return Choice(tuple(candidates))


BranchMode = Literal["branch", "fork"]


def branch_policy(mode: BranchMode) -> BranchPolicy:
    return {"branch": NamedBranchPolicy, "fork": EveryForkPolicy}[mode]()


# --- verification of skipped / unproven concepts ---


class VerificationCadence(Protocol):
    def is_due(self, lessons_since_last_verification: int) -> bool: ...


@dataclass(frozen=True, slots=True)
class EveryNthLesson:
    n: int = 3

    def __post_init__(self) -> None:
        if self.n < 1:
            raise ValueError("n must be at least 1")

    def is_due(self, lessons_since_last_verification: int) -> bool:
        return lessons_since_last_verification >= self.n


def verification_cadence(every_n_lessons: int = 3) -> VerificationCadence:
    return EveryNthLesson(every_n_lessons)


# --- retrieval checks (TECH_SPEC D26) ---


class RetrievalPolicy(Protocol):
    def is_due(self, lessons_since_last_retrieval: int, zone: Zone) -> bool:
        """Whether to weave in an early review of something already learned (D73)."""
        ...


@dataclass(frozen=True, slots=True)
class EveryNthOrWhenTiring:
    """Every `n` lessons; and as an attention reset when the learning gauge leaves green,
    at most every `tiring_gap` lessons so a tired learner still makes progress."""

    n: int = 4
    tiring_gap: int = 2

    def __post_init__(self) -> None:
        if self.n < 1 or self.tiring_gap < 1:
            raise ValueError("n and tiring_gap must be at least 1")

    def is_due(self, lessons_since_last_retrieval: int, zone: Zone) -> bool:
        if zone is not Zone.GREEN:
            return lessons_since_last_retrieval >= self.tiring_gap
        return lessons_since_last_retrieval >= self.n


def retrieval_policy(every_n_lessons: int = 4) -> RetrievalPolicy:
    return EveryNthOrWhenTiring(every_n_lessons)
