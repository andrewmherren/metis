"""Row <-> domain mapping, so the engine never sees SQLAlchemy objects."""

from app.engine import Concept, ConceptGraph, ConceptState, LearnerModel, Memory, Standing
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
        learner.restore(
            row.concept_key,
            ConceptState(
                standing=Standing(row.standing),
                mastery=row.mastery,
                attempts=row.attempts,
                last_seen=row.last_seen,
                memory=_memory(row),
                priority_adjustment=row.priority_adjustment,
            ),
        )
    return learner


def _memory(row: ConceptStateRow) -> Memory | None:
    if (
        row.next_review is None
        or row.last_review is None
        or row.review_stability is None
        or row.review_difficulty is None
    ):
        return None
    return Memory(row.next_review, row.last_review, row.review_stability, row.review_difficulty)


def apply_state(row: ConceptStateRow, state: ConceptState) -> None:
    row.standing = state.standing.value
    row.mastery = state.mastery
    row.attempts = state.attempts
    row.last_seen = state.last_seen
    memory = state.memory
    row.next_review = memory.due if memory else None
    row.last_review = memory.last_review if memory else None
    row.review_stability = memory.stability if memory else None
    row.review_difficulty = memory.difficulty if memory else None
    row.priority_adjustment = state.priority_adjustment
