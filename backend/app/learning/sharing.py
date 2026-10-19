"""Sharing a course (TECH_SPEC D60): a copy of its map for someone else, by email.

- **A share is a snapshot** of the map as it is when shared (ideas, links, title, topic),
  so the sharer can delete or regenerate theirs meanwhile. No progress, lessons, messages,
  level or branching settings go with it.
- **The recipient accepts or declines** under "Shared with you" on My courses, once their
  account's email is proven to be the one it was sent to. Accepting makes an independent
  copy: a draft map of their own to review and approve, counted toward their map limit.
- **Nothing says whether an email has an account:** sharing works the same either way, so
  it can't be used to find out who's registered. Notices and invites are sent by the API
  layer (it has the mailer and the feature flags).
"""

import uuid
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import select

from app import audit
from app.accounts import Unauthorized
from app.domain import CurriculumStatus, LearnerKind
from app.errors import ErrorCode
from app.learning.base import UseCase
from app.learning.curricula import Curricula
from app.learning.errors import InvalidInput, NotFound
from app.learning.presenters import summary_view
from app.learning.views import CurriculumSummaryView
from app.models import ConceptRow, CourseShareRow, CurriculumRow, LearnerRow


@dataclass(frozen=True, slots=True)
class ShareView:
    id: uuid.UUID
    email: str  # who it's for
    from_email: str | None  # who it's from
    title: str
    ideas: int
    created_at: datetime


class Sharing(UseCase):
    def share(self, curriculum_id: uuid.UUID, email: str) -> ShareView:
        """Offer a copy of one of the learner's maps to an email; the same pending offer if
        there's one already. Accounts only: the offer says who it's from, and it emails."""
        if self._principal.kind is not LearnerKind.ACCOUNT:
            raise Unauthorized(ErrorCode.SIGN_IN_FIRST)
        ctx = self._map(curriculum_id, active=False)
        curriculum = ctx.curriculum
        if curriculum.status not in (CurriculumStatus.DRAFT, CurriculumStatus.ACTIVE):
            raise InvalidInput(ErrorCode.NOTHING_TO_SHARE)
        to = email.strip().lower()
        if "@" not in to or len(to) > 320:
            raise InvalidInput(ErrorCode.UNKNOWN_OPTION, field="email")
        if to == (self._principal.email or "").strip().lower():
            raise InvalidInput(ErrorCode.SHARE_WITH_YOURSELF)
        existing = self._session.scalar(
            select(CourseShareRow).where(
                CourseShareRow.source_curriculum_id == curriculum_id,
                CourseShareRow.to_email == to,
                CourseShareRow.status == "pending",
            )
        )
        if existing is not None:
            return self._view(existing)
        concepts = sorted(curriculum.concepts, key=lambda c: c.position)
        row = CourseShareRow(
            from_learner_id=self._owner,
            source_curriculum_id=curriculum_id,
            to_email=to,
            topic=curriculum.topic,
            title=curriculum.title,
            concepts=[_concept_json(c) for c in concepts],
            status="pending",
            created_at=self._clock(),
        )
        self._session.add(row)
        self._session.commit()
        audit.record(audit.Kind.ACTION, "Shared the course", curriculum_id=curriculum_id)
        return self._view(row)

    def outgoing(self, curriculum_id: uuid.UUID) -> list[ShareView]:
        """Offers of this map that haven't been answered yet."""
        self._map(curriculum_id, active=False)
        rows = self._session.scalars(
            select(CourseShareRow)
            .where(
                CourseShareRow.source_curriculum_id == curriculum_id,
                CourseShareRow.from_learner_id == self._owner,
                CourseShareRow.status == "pending",
            )
            .order_by(CourseShareRow.created_at)
        )
        return [self._view(r) for r in rows]

    def withdraw(self, share_id: uuid.UUID) -> None:
        row = self._session.get(CourseShareRow, share_id)
        if row is None or row.from_learner_id != self._owner or row.status != "pending":
            raise NotFound(ErrorCode.SHARE_NOT_FOUND)
        row.status, row.decided_at = "withdrawn", self._clock()
        self._session.commit()

    def incoming(self) -> list[ShareView]:
        """Offers to this learner's proven email, waiting for an answer."""
        email = self._proven_email()
        if email is None:
            return []
        rows = self._session.scalars(
            select(CourseShareRow)
            .where(CourseShareRow.to_email == email, CourseShareRow.status == "pending")
            .order_by(CourseShareRow.created_at.desc())
        )
        return [self._view(r) for r in rows]

    def accept(self, share_id: uuid.UUID) -> CurriculumSummaryView:
        """A copy of the shared map, as a draft of the learner's own to review and approve."""
        row = self._incoming(share_id)
        self._sibling(Curricula).check_map_limit()
        now = self._clock()
        copy = CurriculumRow(
            owner_id=self._owner,
            topic=row.topic,
            title=row.title,
            status=CurriculumStatus.DRAFT,
            created_at=now,
        )
        copy.concepts = [ConceptRow(**concept) for concept in row.concepts]
        self._session.add(copy)
        self._session.flush()
        row.status, row.decided_at, row.copy_curriculum_id = "accepted", now, copy.id
        self._session.commit()
        audit.record(audit.Kind.ACTION, "Accepted a shared course", curriculum_id=copy.id)
        return summary_view(copy)

    def decline(self, share_id: uuid.UUID) -> None:
        row = self._incoming(share_id)
        row.status, row.decided_at = "declined", self._clock()
        self._session.commit()

    def _incoming(self, share_id: uuid.UUID) -> CourseShareRow:
        row = self._session.get(CourseShareRow, share_id)
        email = self._proven_email()
        if row is None or row.status != "pending" or email is None or row.to_email != email:
            raise NotFound(ErrorCode.SHARE_NOT_FOUND)
        return row

    def _proven_email(self) -> str | None:
        """Shares are claimed by email, so only a proven one counts (D38)."""
        principal = self._principal
        if not principal.email or not principal.email_verified:
            return None
        return principal.email.strip().lower()

    def _view(self, row: CourseShareRow) -> ShareView:
        sender = self._session.scalar(
            select(LearnerRow.email).where(LearnerRow.id == row.from_learner_id)
        )
        return ShareView(
            row.id,
            row.to_email,
            sender,
            row.title or row.topic,
            len(row.concepts),
            row.created_at,
        )


def _concept_json(row: ConceptRow) -> dict:
    return {
        "key": row.key,
        "position": row.position,
        "title": row.title,
        "area": row.area,
        "importance": row.importance,
        "goal_relevance": row.goal_relevance,
        "summary": row.summary,
        "why_it_matters": row.why_it_matters,
        "prerequisites": list(row.prerequisites),
    }
