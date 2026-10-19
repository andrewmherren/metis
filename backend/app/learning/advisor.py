"""The course advisor (TECH_SPEC D59): questions about a course as a whole.

Not the tutor in a lesson (that's Ask mode, D21), but someone to talk the course over with:
how its ideas fit, what to learn next, anything about the subject, at the learner's level.
It sees the map with their standing on each idea, their placement conversation (which often
says why they're learning this) and its own conversation with them. It never sees their
lesson messages. It points to ideas on the map whose lessons go deeper; it changes nothing.

With the learner's Dev setting (D57), it may search the web when it's unsure of a fact,
the way Ask mode does (D33).
"""

import uuid
from dataclasses import dataclass

from sqlalchemy import delete, select

from app import audit
from app.accounts.features import Feature, has
from app.domain import Complexity
from app.learning.base import UseCase
from app.learning.curricula import MAX_TEXT_LENGTH, clean
from app.learning.presenters import concept_views
from app.llm.research import Source
from app.models import AdvisorMessageRow, AssessmentRow
from app.tutor import Turn, citations

HISTORY_TURNS = 12  # of the conversation the advisor sees: recent only, bounded cost


@dataclass(frozen=True, slots=True)
class AdvisorMessage:
    role: str  # learner | advisor
    text: str
    concepts: list[str]  # ideas on the map it points to
    sources: list[Source]  # what its answer cites, by number


class Advisor(UseCase):
    def history(self, curriculum_id: uuid.UUID) -> list[AdvisorMessage]:
        self._map(curriculum_id, active=False)  # theirs, or "not found"
        return [_message(row) for row in self._rows(curriculum_id)]

    def ask(self, curriculum_id: uuid.UUID, question: str) -> list[AdvisorMessage]:
        """Answer, and keep both in the course's advisor conversation; returns the new pair."""
        question = clean(question, "Question", MAX_TEXT_LENGTH)
        ctx = self._map(curriculum_id, active=False)
        graph, curriculum = ctx.graph, ctx.curriculum
        standings = {v.key: v.status for v in concept_views(graph, ctx.learner, self._clock())}
        placement = self._placement(curriculum_id)
        history = [
            Turn("learner" if row.role == "learner" else "tutor", row.text)
            for row in self._rows(curriculum_id)[-HISTORY_TURNS:]
        ]
        level, topic = Complexity(curriculum.complexity), curriculum.topic
        may_search = self._may_search()
        self._end_read()

        def advise(sources: list[Source], search: bool):
            return self._tutor.advise(
                graph, topic, standings, placement, history, question, level, sources, search
            )

        advice, found = advise([], may_search), []
        if advice.search_query:
            found = self._tutor.find_advisor_sources(topic, question, advice.search_query)
            if found:
                advice = advise(found, False)
        [answer], cited = citations.cite([advice.answer], [], found)

        now = self._clock()
        rows = [
            AdvisorMessageRow(
                curriculum_id=curriculum_id, role="learner", text=question, created_at=now
            ),
            AdvisorMessageRow(
                curriculum_id=curriculum_id,
                role="advisor",
                text=answer,
                concepts=advice.concept_ids,
                sources=[s.to_json() for s in cited],
                created_at=now,
            ),
        ]
        self._session.add_all(rows)
        self._session.commit()
        audit.record(
            audit.Kind.ACTION,
            "Asked the course advisor",
            data={"concepts": advice.concept_ids, "searched": bool(found)},
            sensitive={"question": question, "answer": answer},
            curriculum_id=curriculum_id,
        )
        return [_message(row) for row in rows]

    def clear(self, curriculum_id: uuid.UUID) -> None:
        """Start the conversation over."""
        self._map(curriculum_id, active=False)
        self._session.execute(
            delete(AdvisorMessageRow).where(AdvisorMessageRow.curriculum_id == curriculum_id)
        )
        self._session.commit()

    def _rows(self, curriculum_id: uuid.UUID) -> list[AdvisorMessageRow]:
        return list(
            self._session.scalars(
                select(AdvisorMessageRow)
                .where(AdvisorMessageRow.curriculum_id == curriculum_id)
                .order_by(AdvisorMessageRow.id)
            )
        )

    def _placement(self, curriculum_id: uuid.UUID) -> list[Turn]:
        """The latest placement conversation: it often says why they're learning this."""
        row = self._session.scalar(
            select(AssessmentRow)
            .where(AssessmentRow.curriculum_id == curriculum_id)
            .order_by(AssessmentRow.started_at.desc())
            .limit(1)
        )
        messages = row.messages if row is not None else []
        return [Turn("learner" if m["role"] == "learner" else "tutor", m["text"]) for m in messages]

    def _may_search(self) -> bool:
        principal = self._principal
        return principal.dev_options.advisor_search and has(
            self._session, principal, Feature.DEV_SETTINGS
        )


def _message(row: AdvisorMessageRow) -> AdvisorMessage:
    return AdvisorMessage(
        row.role,
        row.text,
        list(row.concepts or []),
        [Source.from_json(s) for s in row.sources or []],
    )
