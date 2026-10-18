"""The brief placement assessment (TECH_SPEC D22): an advisor-style conversation."""

import uuid

from sqlalchemy.exc import IntegrityError

from app import audit
from app.domain import Message
from app.engine import place
from app.errors import ErrorCode
from app.learning.base import UseCase
from app.learning.curricula import MAX_TEXT_LENGTH, clean
from app.learning.errors import Conflict
from app.learning.path import set_focus
from app.learning.presenters import MAX_ASSESSMENT_QUESTIONS, assessment_view, questions_asked
from app.learning.repository import messages
from app.learning.views import AssessmentView
from app.models import AssessmentRow
from app.tutor import Turn
from app.tutor.schemas import PriorityNudge


class Assessments(UseCase):
    def start(self, curriculum_id: uuid.UUID) -> AssessmentView:
        """Start (or resume) a brief conversation that places the learner on the map."""
        ctx = self._map(curriculum_id)
        existing = self._repo.open_assessment(curriculum_id)
        if existing is not None:
            return assessment_view(existing)
        graph, topic = ctx.graph, ctx.curriculum.topic
        self._end_read()
        turn = self._tutor.assess(graph, topic, [], MAX_ASSESSMENT_QUESTIONS)
        row = AssessmentRow(
            curriculum_id=curriculum_id,
            messages=[Message("tutor", turn.reply).to_json()],
            started_at=self._clock(),
            placed=[],
        )
        self._session.add(row)
        try:
            self._session.commit()
        except IntegrityError:  # a concurrent request started one first
            self._session.rollback()
            existing = self._repo.open_assessment(curriculum_id)
            return assessment_view(existing or row)
        audit.record(audit.Kind.ACTION, "Started a placement assessment")
        return assessment_view(row)

    def reply(self, assessment_id: uuid.UUID, message: str) -> AssessmentView:
        answer = Message("learner", clean(message, "Answer", MAX_TEXT_LENGTH))
        row = self._open(assessment_id)
        asked = questions_asked(row)
        return self._assess(
            row, [*messages(row.messages), answer], MAX_ASSESSMENT_QUESTIONS - asked
        )

    def finish(self, assessment_id: uuid.UUID) -> AssessmentView:
        """Place the learner now, with whatever the conversation has shown so far."""
        row = self._open(assessment_id)
        return self._assess(row, messages(row.messages), turns_left=0)

    def _open(self, assessment_id: uuid.UUID) -> AssessmentRow:
        row = self._repo.assessment(assessment_id)
        self._map(row.curriculum_id)  # not theirs: "not found"
        if row.finished_at is not None:
            raise Conflict(ErrorCode.ASSESSMENT_FINISHED)
        return row

    def _assess(
        self, row: AssessmentRow, conversation: list[Message], turns_left: int
    ) -> AssessmentView:
        ctx = self._map(row.curriculum_id)
        graph, topic, seen = ctx.graph, ctx.curriculum.topic, len(row.messages)
        transcript = [Turn(m.role, m.text) for m in conversation]
        self._end_read()
        turn = self._tutor.assess(graph, topic, transcript, turns_left)

        row = self._repo.assessment(row.id, for_update=True)
        if len(row.messages) != seen or row.finished_at is not None:
            self._session.rollback()
            raise Conflict(ErrorCode.CHANGED_MEANWHILE)
        row.messages = [m.to_json() for m in [*conversation, Message("tutor", turn.reply)]]
        if turn.done:
            ctx.forget_learner()
            learner = ctx.learner
            row.placed = place(graph, learner, turn.known_concept_ids)
            for nudge in turn.nudges:
                learner.adjust_priority(nudge.concept_id, nudge.factor)
            row.level = turn.level
            row.summary = turn.reply
            row.finished_at = self._clock()
            self._repo.save_learner(ctx.id, learner)
            set_focus(ctx.curriculum, None)
            self._repo.abandon_pending(ctx.id, self._clock())  # the path changed; start afresh
            audit.record(
                audit.Kind.RESULT,
                f"Assessment placed the learner ({len(row.placed)} skipped)",
                data={
                    "judged_known": turn.known_concept_ids,
                    "skipped": row.placed,
                    "nudges": _factors(turn.nudges),
                },
                # The model's words about the learner paraphrase what they typed (review S7).
                sensitive={
                    "conversation": row.messages,
                    "level": turn.level,
                    "nudge_reasons": {n.concept_id: n.reason for n in turn.nudges},
                },
            )
        self._session.commit()
        return assessment_view(row)


def _factors(nudges: list[PriorityNudge]) -> dict[str, float]:
    return {n.concept_id: n.factor for n in nudges}
