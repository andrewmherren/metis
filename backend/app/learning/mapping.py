"""Row <-> domain mapping, so the engine never sees SQLAlchemy objects."""

from datetime import timedelta

from app.engine import Concept, ConceptGraph, ConceptState, LearnerModel, Standing
from app.models import ConceptRow, ConceptStateRow, CurriculumRow


def concept_from_row(row: ConceptRow) -> Concept:
    return Concept(
        id=row.key,
        title=row.title,
        summary=row.summary,
        why_it_matters=row.why_it_matters,
        area=row.area,
        importance=row.importance if row.importance is not None else 3,
        goal_relevance=row.goal_relevance if row.goal_relevance is not None else 3,
        prerequisites=frozenset(row.prerequisites),
    )


def graph_from_rows(curriculum: CurriculumRow) -> ConceptGraph:
    return ConceptGraph(concept_from_row(row) for row in curriculum.concepts)


def concept_row(concept: Concept, position: int) -> ConceptRow:
    return ConceptRow(
        key=concept.id,
        position=position,
        title=concept.title,
        area=concept.area,
        importance=concept.importance,
        goal_relevance=concept.goal_relevance,
        summary=concept.summary,
        why_it_matters=concept.why_it_matters,
        prerequisites=sorted(concept.prerequisites),
    )


def concept_rows(graph: ConceptGraph) -> list[ConceptRow]:
    return [concept_row(c, graph.rank(c.id)) for c in graph]


def learner_from_rows(rows: list[ConceptStateRow]) -> LearnerModel:
    learner = LearnerModel()
    for row in rows:
        interval = row.review_interval_seconds
        learner.restore(
            row.concept_key,
            ConceptState(
                standing=Standing(row.standing),
                mastery=row.mastery,
                attempts=row.attempts,
                last_seen=row.last_seen,
                review_interval=timedelta(seconds=interval) if interval is not None else None,
                next_review=row.next_review,
                priority_adjustment=row.priority_adjustment,
            ),
        )
    return learner


def apply_state(row: ConceptStateRow, state: ConceptState) -> None:
    row.standing = state.standing.value
    row.mastery = state.mastery
    row.attempts = state.attempts
    row.last_seen = state.last_seen
    row.review_interval_seconds = (
        state.review_interval.total_seconds() if state.review_interval is not None else None
    )
    row.next_review = state.next_review
    row.priority_adjustment = state.priority_adjustment
