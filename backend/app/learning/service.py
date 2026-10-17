"""LearningService: the use cases behind the API.

Each method loads rows, rebuilds the engine's domain objects, lets the engine decide and the
tutor teach, then persists the result. Time comes from an injected clock, so the flow is
testable end to end with a fixed time and a fake LLM.
"""

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engine import ConceptGraph, ConceptState, LearnerModel, pick_next_concept
from app.learning.mapping import apply_state, concept_rows, graph_from_rows, learner_from_rows
from app.models import ConceptStateRow, CurriculumRow, LessonRow, ParkedQuestionRow
from app.tutor import Grade, Tutor

Clock = Callable[[], datetime]
ConceptStatus = Literal["locked", "available", "in_progress", "mastered", "review_due"]

MAX_TOPIC_LENGTH = 200
MAX_TEXT_LENGTH = 4000


class NotFound(LookupError):
    pass


class Conflict(RuntimeError):
    """The request doesn't fit the current state (e.g. answering a lesson twice)."""


class InvalidInput(ValueError):
    pass


@dataclass(frozen=True)
class ConceptView:
    key: str
    title: str
    summary: str
    why_it_matters: str
    prerequisites: list[str]
    status: ConceptStatus
    mastery: float


@dataclass(frozen=True)
class CurriculumView:
    curriculum: CurriculumRow
    concepts: list[ConceptView]


@dataclass(frozen=True)
class AnswerResult:
    lesson: LessonRow
    grade: Grade
    state: ConceptState
    mastered: bool


@dataclass(frozen=True)
class QuestionResult:
    concept_key: str
    concept_title: str
    short_answer: str
    parked: bool  # False when the concept is already mastered: nothing to wait for


class LearningService:
    def __init__(self, session: Session, tutor: Tutor, clock: Clock = lambda: datetime.now(UTC)):
        self._session = session
        self._tutor = tutor
        self._clock = clock

    # --- curricula ---

    def create_curriculum(self, topic: str) -> CurriculumView:
        topic = _clean(topic, "Topic", MAX_TOPIC_LENGTH)
        graph = self._tutor.generate_concept_graph(topic)
        curriculum = CurriculumRow(topic=topic, created_at=self._clock())
        curriculum.concepts = concept_rows(graph)
        self._session.add(curriculum)
        self._session.commit()
        return self._view(curriculum, graph, LearnerModel())

    def list_curricula(self) -> list[CurriculumRow]:
        query = select(CurriculumRow).order_by(CurriculumRow.created_at.desc())
        return list(self._session.scalars(query))

    def get_curriculum(self, curriculum_id: uuid.UUID) -> CurriculumView:
        curriculum = self._curriculum(curriculum_id)
        return self._view(curriculum, graph_from_rows(curriculum), self._learner(curriculum_id))

    def approve(self, curriculum_id: uuid.UUID) -> CurriculumView:
        curriculum = self._curriculum(curriculum_id)
        curriculum.status = "active"
        self._session.commit()
        return self.get_curriculum(curriculum_id)

    def delete(self, curriculum_id: uuid.UUID) -> None:
        self._session.delete(self._curriculum(curriculum_id))
        self._session.commit()

    # --- learning loop ---

    def current_lesson(self, curriculum_id: uuid.UUID) -> LessonRow | None:
        """The unanswered lesson if there is one; otherwise teach whatever the engine picks.

        Returns None when the whole curriculum is mastered and no review is due.
        """
        curriculum = self._active_curriculum(curriculum_id)
        pending = self._session.scalar(
            select(LessonRow)
            .where(LessonRow.curriculum_id == curriculum_id, LessonRow.answered_at.is_(None))
            .order_by(LessonRow.created_at.desc())
        )
        if pending is not None:
            return pending

        graph = graph_from_rows(curriculum)
        learner = self._learner(curriculum_id)
        now = self._clock()
        step = pick_next_concept(graph, learner, now)
        if step is None:
            return None

        parked = self._parked_questions(curriculum_id, step.concept_id)
        content = self._tutor.write_lesson(
            graph, step.concept_id, learner.mastered(), [p.question for p in parked]
        )
        for question in parked:
            question.released_at = now
        lesson = LessonRow(
            curriculum_id=curriculum_id,
            concept_key=step.concept_id,
            reason=step.reason.value,
            explanation=content.explanation,
            example=content.example,
            check_question=content.check_question,
            new_terms=content.new_terms,
            created_at=now,
        )
        self._session.add(lesson)
        self._session.commit()
        return lesson

    def submit_answer(self, lesson_id: uuid.UUID, answer: str) -> AnswerResult:
        lesson = self._session.get(LessonRow, lesson_id)
        if lesson is None:
            raise NotFound("Lesson not found")
        if lesson.answered_at is not None:
            raise Conflict("This lesson was already answered")
        answer = _clean(answer, "Answer", MAX_TEXT_LENGTH, allow_empty=True)

        curriculum = self._curriculum(lesson.curriculum_id)
        graph = graph_from_rows(curriculum)
        grade = self._tutor.grade_answer(graph, lesson.concept_key, lesson.check_question, answer)

        now = self._clock()
        learner = self._learner(curriculum.id)
        state = learner.record_answer(lesson.concept_key, grade.score, now)
        self._save_state(curriculum.id, lesson.concept_key, state)

        lesson.answer = answer
        lesson.score = grade.score
        lesson.feedback = grade.feedback
        lesson.misconceptions = grade.misconceptions
        lesson.answered_at = now
        self._session.commit()
        return AnswerResult(lesson, grade, state, learner.is_mastered(lesson.concept_key))

    def ask_question(self, curriculum_id: uuid.UUID, question: str) -> QuestionResult:
        """Answer briefly now; park the question with the concept that will answer it fully."""
        curriculum = self._active_curriculum(curriculum_id)
        question = _clean(question, "Question", MAX_TEXT_LENGTH)
        graph = graph_from_rows(curriculum)
        routing = self._tutor.route_question(graph, question)

        already_learned = self._learner(curriculum_id).is_mastered(routing.concept_id)
        if not already_learned:
            self._session.add(
                ParkedQuestionRow(
                    curriculum_id=curriculum_id,
                    concept_key=routing.concept_id,
                    question=question,
                    short_answer=routing.short_answer,
                    asked_at=self._clock(),
                )
            )
            self._session.commit()
        return QuestionResult(
            concept_key=routing.concept_id,
            concept_title=graph[routing.concept_id].title,
            short_answer=routing.short_answer,
            parked=not already_learned,
        )

    # --- helpers ---

    def _curriculum(self, curriculum_id: uuid.UUID) -> CurriculumRow:
        curriculum = self._session.get(CurriculumRow, curriculum_id)
        if curriculum is None:
            raise NotFound("Curriculum not found")
        return curriculum

    def _active_curriculum(self, curriculum_id: uuid.UUID) -> CurriculumRow:
        curriculum = self._curriculum(curriculum_id)
        if curriculum.status != "active":
            raise Conflict("Approve the concept map before starting lessons")
        return curriculum

    def _learner(self, curriculum_id: uuid.UUID) -> LearnerModel:
        rows = self._session.scalars(
            select(ConceptStateRow).where(ConceptStateRow.curriculum_id == curriculum_id)
        )
        return learner_from_rows(list(rows))

    def _save_state(self, curriculum_id: uuid.UUID, key: str, state: ConceptState) -> None:
        row = self._session.get(ConceptStateRow, (curriculum_id, key))
        if row is None:
            row = ConceptStateRow(curriculum_id=curriculum_id, concept_key=key)
            self._session.add(row)
        apply_state(row, state)

    def _parked_questions(self, curriculum_id: uuid.UUID, key: str) -> list[ParkedQuestionRow]:
        query = select(ParkedQuestionRow).where(
            ParkedQuestionRow.curriculum_id == curriculum_id,
            ParkedQuestionRow.concept_key == key,
            ParkedQuestionRow.released_at.is_(None),
        )
        return list(self._session.scalars(query.order_by(ParkedQuestionRow.asked_at)))

    def _view(
        self, curriculum: CurriculumRow, graph: ConceptGraph, learner: LearnerModel
    ) -> CurriculumView:
        now = self._clock()
        mastered = learner.mastered()

        def status(key: str) -> ConceptStatus:
            if key in mastered:
                due = learner.is_due_for_review(key, now) and graph.is_unlocked(key, mastered)
                return "review_due" if due else "mastered"
            if not graph.is_unlocked(key, mastered):
                return "locked"
            return "in_progress" if learner.state(key).attempts > 0 else "available"

        concepts = [
            ConceptView(
                key=c.id,
                title=c.title,
                summary=c.summary,
                why_it_matters=c.why_it_matters,
                prerequisites=sorted(c.prerequisites),
                status=status(c.id),
                mastery=learner.state(c.id).mastery,
            )
            for c in graph
        ]
        return CurriculumView(curriculum, concepts)


def _clean(text: str, field: str, max_length: int, allow_empty: bool = False) -> str:
    text = text.strip()
    if not text and not allow_empty:
        raise InvalidInput(f"{field} must not be empty")
    if len(text) > max_length:
        raise InvalidInput(f"{field} must be at most {max_length} characters")
    return text
