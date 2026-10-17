"""Placement from an assessment: start the learner past what they already know."""

from collections.abc import Iterable

from app.engine.graph import ConceptGraph
from app.engine.learner import CLEARED, LearnerModel


def place(graph: ConceptGraph, learner: LearnerModel, known: Iterable[str]) -> list[str]:
    """Mark concepts judged known (and their foundations) as skipped.

    Skipped rather than passed: an assessment is a best guess, so these come back as
    verification checks, which corrects an over-generous placement. Returns the concepts
    whose standing changed, in teaching order. Unknown ids are ignored.
    """
    targets: set[str] = set()
    for cid in known:
        if cid in graph:
            targets |= {cid} | graph.ancestors_of(cid)
    changed = [
        cid for cid in graph.order if cid in targets and learner.standing(cid) not in CLEARED
    ]
    for cid in changed:
        learner.skip(cid)
    return changed
