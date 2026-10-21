"""Shared lookups and writes for the use cases.

Only queries live here: no decisions, no LLM calls. Rows never leave the learning package.

Ownership is structural (review S10, A2): a Repository is built for one owner, and every
lookup of a map, lesson or assessment is scoped to it, so a new endpoint can't forget the
check. Anyone else's ids are simply "not found", never a hint they exist. Background jobs,
which act on ids an owner-checked request handed them, use `ANY_OWNER` explicitly.
"""

import uuid
from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.domain import CurriculumStatus, Message
from app.engine import LESSONS, REVIEWS, LearnerModel, Reason, StudyEvent
from app.errors import ErrorCode
from app.learning.errors import Conflict, NotFound
from app.learning.mapping import apply_state, learner_from_rows
from app.learning.views import WhyCode
from app.models import (
    AssessmentRow,
    ConceptStateRow,
    CurriculumRow,
    LessonRow,
    ParkedQuestionRow,
    StudyEventRow,
)


class _AnyOwner:
    """For background jobs only: they were handed ids an owner-checked request validated."""


ANY_OWNER = _AnyOwner()
Owner = uuid.UUID | None | _AnyOwner  # None: a visitor, who owns nothing


class Repository:
    def __init__(self, session: Session, owner: Owner) -> None:
        self.session = session
        self.owner = owner

    def _owned(self, query, curriculum_id_column):
        """Restrict a query to rows on this owner's maps."""
        if isinstance(self.owner, _AnyOwner):
            return query
        return query.join(CurriculumRow, CurriculumRow.id == curriculum_id_column).where(
            CurriculumRow.owner_id == self.owner
        )

    def _visitor(self) -> bool:
        return self.owner is None

    # --- curricula ---

    def curriculum(self, curriculum_id: uuid.UUID) -> CurriculumRow:
        """A curriculum this owner owns; anyone else's is "not found"."""
        curriculum = self.session.get(CurriculumRow, curriculum_id)
        mine = isinstance(self.owner, _AnyOwner) or (
            self.owner is not None and curriculum is not None and curriculum.owner_id == self.owner
        )
        if curriculum is None or not mine:
            raise NotFound(ErrorCode.MAP_NOT_FOUND)
        return curriculum

    def active_curriculum(self, curriculum_id: uuid.UUID) -> CurriculumRow:
        curriculum = self.curriculum(curriculum_id)
        if curriculum.status is not CurriculumStatus.ACTIVE:
            raise Conflict(ErrorCode.MAP_NOT_APPROVED)
        return curriculum

    def curricula(self) -> list[CurriculumRow]:
        if not isinstance(self.owner, uuid.UUID):
            return []
        query = (
            select(CurriculumRow)
            .where(CurriculumRow.owner_id == self.owner)
            .order_by(CurriculumRow.created_at.desc())
        )
        return list(self.session.scalars(query))

    def last_studied(self) -> dict[uuid.UUID, datetime]:
        """When the learner last studied each map: their latest answer or question, or else
        the latest session opened on it (study events only began with the gauge, D26)."""
        if not isinstance(self.owner, uuid.UUID):
            return {}
        latest: dict[uuid.UUID, datetime] = {}
        for column, key in (
            (StudyEventRow.occurred_at, StudyEventRow.curriculum_id),
            (LessonRow.created_at, LessonRow.curriculum_id),
        ):
            rows = self.session.execute(
                select(key, func.max(column))
                .join(CurriculumRow, CurriculumRow.id == key)
                .where(CurriculumRow.owner_id == self.owner)
                .group_by(key)
            )
            for curriculum, when in rows:
                if when is not None and (curriculum not in latest or when > latest[curriculum]):
                    latest[curriculum] = when
        return latest

    def count_curricula(self) -> int:
        if not isinstance(self.owner, uuid.UUID):
            return 0
        query = select(func.count()).where(CurriculumRow.owner_id == self.owner)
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
        """A session on one of this owner's maps; `for_update` locks the row and refreshes
        it from the database."""
        if self._visitor():
            raise NotFound(ErrorCode.LESSON_NOT_FOUND)
        query = self._owned(
            select(LessonRow).where(LessonRow.id == lesson_id), LessonRow.curriculum_id
        )
        if for_update:
            query = query.with_for_update(of=LessonRow).execution_options(populate_existing=True)
        lesson = self.session.scalar(query)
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

    def last_finished_reason(self, curriculum_id: uuid.UUID) -> Reason | None:
        reason = self.session.scalar(
            select(LessonRow.reason)
            .where(LessonRow.curriculum_id == curriculum_id, LessonRow.finished_at.is_not(None))
            .order_by(LessonRow.finished_at.desc())
            .limit(1)
        )
        return Reason(reason) if reason is not None else None

    def lessons_since_last(self, curriculum_id: uuid.UUID, reason: Reason) -> int:
        """Lessons (new, continue) finished since the last session of this kind, or ever if
        there was none. Quick checks don't count, so they can't set each other off (D73)."""
        last_of_kind = (
            select(func.max(LessonRow.finished_at))
            .where(LessonRow.curriculum_id == curriculum_id, LessonRow.reason == reason.value)
            .scalar_subquery()
        )
        query = select(func.count()).where(
            LessonRow.curriculum_id == curriculum_id,
            LessonRow.finished_at.is_not(None),
            LessonRow.reason.in_([r.value for r in LESSONS]),
            func.coalesce(LessonRow.finished_at > last_of_kind, True),
        )
        return self.session.scalar(query) or 0

    def reviews_finished_since(self, curriculum_id: uuid.UUID, since: datetime) -> int:
        """Reviews, early ones included, finished since a time: toward the day's limit (D73).
        A practice check the learner asked for on a learned idea doesn't count."""
        query = select(func.count()).where(
            LessonRow.curriculum_id == curriculum_id,
            LessonRow.finished_at >= since,
            LessonRow.reason.in_([r.value for r in REVIEWS]),
            LessonRow.why != WhyCode.PRACTICE.value,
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
        if self._visitor():
            raise NotFound(ErrorCode.ASSESSMENT_NOT_FOUND)
        query = self._owned(
            select(AssessmentRow).where(AssessmentRow.id == assessment_id),
            AssessmentRow.curriculum_id,
        )
        if for_update:
            query = query.with_for_update(of=AssessmentRow).execution_options(
                populate_existing=True
            )
        row = self.session.scalar(query)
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

    def study_events(self, since: datetime) -> list[StudyEvent]:
        """The learner's study across all their maps (the gauge is per learner)."""
        owner = self.owner
        if not isinstance(owner, uuid.UUID):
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
