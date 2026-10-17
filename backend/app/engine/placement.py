"""Start anywhere: apply the result of a knowledge check on a learner-chosen concept."""

from datetime import datetime

from app.engine.graph import ConceptGraph
from app.engine.learner import ConceptState, LearnerModel


def start_at(
    graph: ConceptGraph, learner: LearnerModel, concept_id: str, score: float, now: datetime
) -> ConceptState:
    """Record the check on `concept_id`, and mark its uncleared ancestors as skipped.

    The ancestors are skipped whether or not the check passed: the learner chose to start
    here, so its foundations are assumed known until verification says otherwise. A failed
    check leaves the concept itself UNPROVEN (cleared, shown yellow) and it's taught next.
    """
    for ancestor in graph.ancestors_of(concept_id):
        learner.skip(ancestor)
    return learner.record_check(concept_id, score, now)
