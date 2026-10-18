"""Shared lookups and writes for the use cases (code review #2).

Only queries live here: no decisions, no LLM calls. Rows never leave the learning package.
"""

import uuid
from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.domain import CurriculumStatus, Message
from app.engine import LearnerModel, Reason, StudyEvent
from app.errors import ErrorCode
from app.learning.errors import Conflict, NotFound
from app.learning.mapping import apply_state, learner_from_rows
from app.models import (
    AssessmentRow,
    ConceptStateRow,
    CurriculumRow,
    LessonRow,
    ParkedQuestionRow,
    StudyEventRow,
)


class Repository:
    def __init__(self, session: Session) -> None:
        self.session = session

    # --- curricula ---

    def curriculum(self, curriculum_id: uuid.UUID, owner: uuid.UUID | None) -> CurriculumRow:
        """A curriculum, if `owner` owns it. Anyone else gets "not found", never a hint that
        it exists."""
        curriculum = self.session.get(CurriculumRow, curriculum_id)
        if curriculum is None or owner is None or curriculum.owner_id != owner:
            raise NotFound(ErrorCode.MAP_NOT_FOUND)
        return curriculum

    def active_curriculum(self, curriculum_id: uuid.UUID, owner: uuid.UUID | None) -> CurriculumRow:
        curriculum = self.curriculum(curriculum_id, owner)
        if curriculum.status is not CurriculumStatus.ACTIVE:
            raise Conflict(ErrorCode.MAP_NOT_APPROVED)
        return curriculum

    def curricula(self, owner: uuid.UUID | None) -> list[CurriculumRow]:
        if owner is None:
            return []
        query = (
            select(CurriculumRow)
            .where(CurriculumRow.owner_id == owner)
            .order_by(CurriculumRow.created_at.desc())
        )
        return list(self.session.scalars(query))

    def count_curricula(self, owner: uuid.UUID) -> int:
        query = select(func.count()).where(CurriculumRow.owner_id == owner)
        return self.session.scalar(query) or 0

    # --- learner state ---

    def learner(self, curriculum_id: uuid.UUID) -> LearnerModel:
        rows = self.session.scalars(
            select(ConceptStateRow).where(ConceptStateRow.curriculum_id == curriculum_id)
        )
        return learner_from_rows(list(rows))

    def save_learner(self, curriculum_id: uuid.UUID, learner: LearnerModel) -> None:
        for key, state in learner.states().items():
            row = self.session.get(ConceptStateRow, (curriculum_id, key))
            if row is None:
                row = ConceptStateRow(curriculum_id=curriculum_id, concept_key=key)
                self.session.add(row)
            apply_state(row, state)

    # --- sessions ---

    def lesson(self, lesson_id: uuid.UUID, *, for_update: bool = False) -> LessonRow:
        """A session; `for_update` locks the row and refreshes it from the database."""
        lesson = self.session.get(
            LessonRow, lesson_id, with_for_update=for_update, populate_existing=for_update
        )
        if lesson is None:
            raise NotFound(ErrorCode.LESSON_NOT_FOUND)
        return lesson

    def pending_lesson(self, curriculum_id: uuid.UUID) -> LessonRow | None:
        return self.session.scalar(
            select(LessonRow)
            .where(LessonRow.curriculum_id == curriculum_id, LessonRow.finished_at.is_(None))
            .order_by(LessonRow.created_at.desc())
            .limit(1)
        )

    def abandon_pending(self, curriculum_id: uuid.UUID, now: datetime) -> None:
        """Close unfinished sessions when the learner changes direction."""
        open_lessons = self.session.scalars(
            select(LessonRow).where(
                LessonRow.curriculum_id == curriculum_id, LessonRow.finished_at.is_(None)
            )
        )
        for pending in list(open_lessons):
            if any(m["role"] == "learner" for m in pending.messages):
                # Keep a conversation the learner took part in; just close it.
                pending.finished_at = now
                continue
            # Untouched: drop it, and its released questions go back to waiting.
            self.session.execute(
                update(ParkedQuestionRow)
                .where(
                    ParkedQuestionRow.curriculum_id == curriculum_id,
                    ParkedQuestionRow.concept_key == pending.concept_key,
                    ParkedQuestionRow.released_at == pending.created_at,
                )
                .values(released_at=None)
            )
            self.session.delete(pending)
        self.session.flush()

    def finished_lessons(self, curriculum_id: uuid.UUID, key: str) -> list[LessonRow]:
        """Every finished session on a concept, oldest first."""
        query = select(LessonRow).where(
            LessonRow.curriculum_id == curriculum_id,
            LessonRow.concept_key == key,
            LessonRow.finished_at.is_not(None),
        )
        return list(self.session.scalars(query.order_by(LessonRow.created_at)))

    def recent_sessions(self, curriculum_id: uuid.UUID, limit: int) -> list[LessonRow]:
        """The latest sessions the learner took part in (answered or asked), newest first."""
        query = (
            select(LessonRow)
            .where(LessonRow.curriculum_id == curriculum_id)
            .order_by(LessonRow.created_at.desc())
            .limit(limit * 3)  # untouched sessions are skipped below
        )
        taken_part = [
            row
            for row in self.session.scalars(query)
            if any(m["role"] == "learner" for m in row.messages)
        ]
        return taken_part[:limit]

    def last_finished_concept(self, curriculum_id: uuid.UUID) -> str | None:
        return self.session.scalar(
            select(LessonRow.concept_key)
            .where(LessonRow.curriculum_id == curriculum_id, LessonRow.finished_at.is_not(None))
            .order_by(LessonRow.finished_at.desc())
            .limit(1)
        )

    def finished_since_last(self, curriculum_id: uuid.UUID, reason: Reason) -> int:
        """Sessions finished since the last one of this kind (or ever, if there was none)."""
        last_of_kind = (
            select(func.max(LessonRow.finished_at))
            .where(LessonRow.curriculum_id == curriculum_id, LessonRow.reason == reason.value)
            .scalar_subquery()
        )
        query = select(func.count()).where(
            LessonRow.curriculum_id == curriculum_id,
            LessonRow.finished_at.is_not(None),
            func.coalesce(LessonRow.finished_at > last_of_kind, True),
        )
        return self.session.scalar(query) or 0

    # --- parked questions ---

    def parked_questions(self, curriculum_id: uuid.UUID, key: str) -> list[ParkedQuestionRow]:
        query = select(ParkedQuestionRow).where(
            ParkedQuestionRow.curriculum_id == curriculum_id,
            ParkedQuestionRow.concept_key == key,
            ParkedQuestionRow.released_at.is_(None),
        )
        return list(self.session.scalars(query.order_by(ParkedQuestionRow.asked_at)))

    def release_parked(self, ids: Sequence[uuid.UUID], at: datetime) -> None:
        if ids:
            self.session.execute(
                update(ParkedQuestionRow)
                .where(ParkedQuestionRow.id.in_(ids), ParkedQuestionRow.released_at.is_(None))
                .values(released_at=at)
            )

    # --- assessments ---

    def assessment(self, assessment_id: uuid.UUID, *, for_update: bool = False) -> AssessmentRow:
        row = self.session.get(
            AssessmentRow, assessment_id, with_for_update=for_update, populate_existing=for_update
        )
        if row is None:
            raise NotFound(ErrorCode.ASSESSMENT_NOT_FOUND)
        return row

    def open_assessment(self, curriculum_id: uuid.UUID) -> AssessmentRow | None:
        return self.session.scalar(
            select(AssessmentRow).where(
                AssessmentRow.curriculum_id == curriculum_id,
                AssessmentRow.finished_at.is_(None),
            )
        )

    # --- study events (the learning gauge) ---

    def study_events(self, since: datetime, owner: uuid.UUID | None) -> list[StudyEvent]:
        """The learner's study across all their maps (the gauge is per learner)."""
        if owner is None:
            return []
        rows = self.session.scalars(
            select(StudyEventRow)
            .join(CurriculumRow, CurriculumRow.id == StudyEventRow.curriculum_id)
            .where(StudyEventRow.occurred_at > since, CurriculumRow.owner_id == owner)
        )
        return [
            StudyEvent(r.occurred_at, r.kind, r.mastered_before, r.score, r.latency_ms)  # type: ignore[arg-type]
            for r in rows
        ]


def messages(rows: Sequence[dict]) -> list[Message]:
    return [Message.from_json(m) for m in rows]
