"""Questions that jump ahead: a short answer now, parked for the lesson that covers them."""

import uuid

from app import audit
from app.engine import Standing
from app.learning.base import UseCase
from app.learning.curricula import MAX_TEXT_LENGTH, clean
from app.learning.views import QuestionResult
from app.models import ParkedQuestionRow


class Tangents(UseCase):
    def ask(self, curriculum_id: uuid.UUID, question: str) -> QuestionResult:
        """Answer briefly now; park the question with the concept that will answer it fully."""
        question = clean(question, "Question", MAX_TEXT_LENGTH)
        ctx = self._map(curriculum_id)
        graph, learner = ctx.graph, ctx.learner
        self._end_read()
        routing = self._tutor.route_question(graph, question)

        already_learned = learner.standing(routing.concept_id) is Standing.PASSED
        audit.record(
            audit.Kind.ACTION,
            f"Tangent question routed to {routing.concept_id}",
            data={"concept": routing.concept_id, "parked": not already_learned},
            sensitive={"question": question, "short_answer": routing.short_answer},
        )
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
