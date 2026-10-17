"""Tutor: the LLM tasks the app needs, with model output validated before the engine sees it."""

import math
from collections.abc import Iterable

from app.engine import Concept, ConceptGraph, GraphError
from app.llm import LLMError, StructuredLLM
from app.tutor import prompts
from app.tutor.schemas import GeneratedCurriculum, Grade, Lesson, QuestionRouting

MIN_CONCEPTS = 5


class Tutor:
    def __init__(
        self,
        llm: StructuredLLM,
        *,
        tutor_model: str,
        grader_model: str,
        graph_attempts: int = 2,
    ) -> None:
        self._llm = llm
        self._tutor_model = tutor_model
        self._grader_model = grader_model
        self._graph_attempts = graph_attempts

    def generate_concept_graph(self, topic: str) -> ConceptGraph:
        """Ask for a curriculum and validate it as a DAG, feeding errors back for a retry."""
        error: str | None = None
        for _ in range(self._graph_attempts):
            curriculum = self._llm.generate(
                system=prompts.TUTOR_SYSTEM,
                prompt=prompts.curriculum_prompt(topic, previous_error=error),
                output_type=GeneratedCurriculum,
                model=self._tutor_model,
                effort="high",
            )
            try:
                return _to_graph(curriculum)
            except GraphError as exc:
                error = str(exc)
        raise LLMError(f"No valid curriculum after {self._graph_attempts} attempts: {error}")

    def write_lesson(
        self,
        graph: ConceptGraph,
        concept_id: str,
        mastered: Iterable[str],
        parked_questions: Iterable[str] = (),
    ) -> Lesson:
        """Write a lesson that builds only on what the learner has mastered.

        This is the fix for "it goes too deep": the model is told exactly what the learner
        knows and which later concepts are off limits.
        """
        mastered_ids = set(mastered)
        known = [c for c in graph if c.id in mastered_ids]
        not_yet = [c for c in graph if c.id not in mastered_ids and c.id != concept_id]
        lesson = self._llm.generate(
            system=prompts.TUTOR_SYSTEM,
            prompt=prompts.lesson_prompt(graph[concept_id], known, not_yet, parked_questions),
            output_type=Lesson,
            model=self._tutor_model,
            effort="medium",
        )
        if not lesson.explanation.strip() or not lesson.check_question.strip():
            raise LLMError("Lesson is missing its explanation or check question")
        return lesson

    def grade_answer(
        self, graph: ConceptGraph, concept_id: str, question: str, answer: str
    ) -> Grade:
        if not answer.strip():
            return Grade(score=0.0, feedback="No answer was given.", misconceptions=[])
        grade = self._llm.generate(
            system=prompts.GRADER_SYSTEM,
            prompt=prompts.grading_prompt(graph[concept_id], question, answer),
            output_type=Grade,
            model=self._grader_model,
            effort="medium",
        )
        # Scores feed the mastery model directly; an out-of-range one means the output is broken.
        if not math.isfinite(grade.score) or not 0 <= grade.score <= 1:
            raise LLMError(f"Grader returned an invalid score: {grade.score}")
        return grade

    def route_question(self, graph: ConceptGraph, question: str) -> QuestionRouting:
        """Find which concept answers an out-of-order question, plus a one-line answer for now."""
        routing = self._llm.generate(
            system=prompts.TUTOR_SYSTEM,
            prompt=prompts.routing_prompt(question, graph),
            output_type=QuestionRouting,
            model=self._tutor_model,
            effort="low",
        )
        if routing.concept_id not in graph:
            raise LLMError(f"Question routed to unknown concept {routing.concept_id!r}")
        return routing


def _to_graph(curriculum: GeneratedCurriculum) -> ConceptGraph:
    if len(curriculum.concepts) < MIN_CONCEPTS:
        raise GraphError(f"Only {len(curriculum.concepts)} concepts; need at least {MIN_CONCEPTS}")
    for c in curriculum.concepts:
        if not c.id.strip() or not c.title.strip():
            raise GraphError("Every concept needs a non-empty id and title")
    return ConceptGraph(
        Concept(
            id=c.id.strip(),
            title=c.title.strip(),
            summary=c.summary.strip(),
            why_it_matters=c.why_it_matters.strip(),
            prerequisites=frozenset(p.strip() for p in c.prerequisites),
        )
        for c in curriculum.concepts
    )
