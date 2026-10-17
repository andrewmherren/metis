"""Row <-> domain mapping, so the engine never sees SQLAlchemy objects."""

from datetime import timedelta

from app.engine import Concept, ConceptGraph, ConceptState, LearnerModel
from app.models import ConceptRow, ConceptStateRow, CurriculumRow


def graph_from_rows(curriculum: CurriculumRow) -> ConceptGraph:
    return ConceptGraph(
        Concept(
            id=row.key,
            title=row.title,
            summary=row.summary,
            why_it_matters=row.why_it_matters,
            prerequisites=frozenset(row.prerequisites),
        )
        for row in curriculum.concepts  # ordered by position
    )


def concept_rows(graph: ConceptGraph) -> list[ConceptRow]:
    return [
        ConceptRow(
            key=c.id,
            position=graph.rank(c.id),
            title=c.title,
            summary=c.summary,
            why_it_matters=c.why_it_matters,
            prerequisites=sorted(c.prerequisites),
        )
        for c in graph
    ]


def learner_from_rows(rows: list[ConceptStateRow]) -> LearnerModel:
    learner = LearnerModel()
    for row in rows:
        interval = row.review_interval_seconds
        learner.restore(
            row.concept_key,
            ConceptState(
                mastery=row.mastery,
                attempts=row.attempts,
                last_seen=row.last_seen,
                review_interval=timedelta(seconds=interval) if interval is not None else None,
                next_review=row.next_review,
            ),
        )
    return learner


def apply_state(row: ConceptStateRow, state: ConceptState) -> None:
    row.mastery = state.mastery
    row.attempts = state.attempts
    row.last_seen = state.last_seen
    row.review_interval_seconds = (
        state.review_interval.total_seconds() if state.review_interval is not None else None
    )
    row.next_review = state.next_review
