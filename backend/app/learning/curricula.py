"""Curricula: create, list, view, approve, settings, delete, and the debug snapshot."""

import uuid
from collections.abc import Sequence
from dataclasses import replace
from datetime import UTC, datetime
from typing import get_args

from app.accounts import SecurityKind, record_security
from app.audit.context import set_ids
from app.domain import Complexity, CurriculumStatus, LinkSource
from app.engine import (
    REVIEW_LIMITS,
    BranchMode,
    ReviewMode,
    Standing,
    lessons_to_goal,
    priorities,
    recommended_lessons_to_goal,
)
from app.errors import ErrorCode
from app.learning.background import INTERRUPTED, generation_stalled
from app.learning.base import UseCase
from app.learning.errors import Conflict, InvalidInput, LimitReached
from app.learning.mapping import graph_from_rows
from app.learning.presenters import concept_views, curriculum_view, summary_view
from app.learning.views import CourseView, CurriculumSummaryView, CurriculumView
from app.models import CurriculumRow

MAX_TOPIC_LENGTH = 1000  # room to explain what you're after (D37)
MAX_TEXT_LENGTH = 4000


# What counts as learned on "My courses": passed, or skipped ahead (not "keep practicing").
CLEARED_FOR_PROGRESS = frozenset({Standing.PASSED, Standing.SKIPPED})


class Curricula(UseCase):
    def start(self, topic: str) -> CurriculumSummaryView:
        """Create the curriculum row; the map itself is drawn by `CurriculumGenerator`."""
        topic = clean(topic, "Topic", MAX_TOPIC_LENGTH)
        self.check_map_limit()
        owner, now = self._owner, self._clock()
        curriculum = CurriculumRow(
            owner_id=owner,
            topic=topic,
            created_at=now,
            generation_heartbeat_at=now,
        )
        self._session.add(curriculum)
        self._session.commit()
        set_ids(curriculum_id=curriculum.id)
        return summary_view(curriculum)

    def check_map_limit(self) -> None:
        """Refuse a new map (drawn, or a shared copy) past the learner's plan's limit."""
        owner, now = self._owner, self._clock()
        if owner is None:
            raise InvalidInput(ErrorCode.LEARNER_NEEDED)
        limit = self._policies.usage.may_create_curriculum(
            self._principal.kind, self._principal.plan, self._repo.count_curricula()
        )
        if not limit.allowed:
            record_security(
                self._session, SecurityKind.LIMIT_REACHED, owner, now, limit=limit.limit
            )
            self._session.commit()
            raise LimitReached(limit.code or ErrorCode.MAP_LIMIT_ACCOUNT, limit=limit.limit)

    def list(self) -> list[CurriculumSummaryView]:
        return [summary_view(c) for c in self._repo.curricula()]

    def courses(self) -> Sequence[CourseView]:
        """Every map with where the learner is in it, most recently studied first (D39)."""
        studied = self._repo.last_studied()
        courses = [self._course(row, studied.get(row.id)) for row in self._repo.curricula()]
        epoch = datetime.min.replace(tzinfo=UTC)
        return sorted(
            courses, key=lambda c: c.last_studied_at or c.created_at or epoch, reverse=True
        )

    def _course(self, row: CurriculumRow, last_studied: datetime | None) -> CourseView:
        learned = 0
        current = to_goal = recommended = None
        if row.status is CurriculumStatus.ACTIVE and row.concepts:
            graph = graph_from_rows(row)
            learner = self._repo.learner(row.id)
            learned = len([c for c in graph if learner.standing(c.id) in CLEARED_FOR_PROGRESS])
            pending = self._repo.pending_lesson(row.id)
            key = pending.concept_key if pending else row.focus_concept
            current = graph[key].title if key and key in graph else None
            to_goal = lessons_to_goal(graph, learner)
            recommended = recommended_lessons_to_goal(graph, learner, priorities(graph, learner))
        return CourseView(
            id=row.id,
            title=row.title or row.topic,
            topic=row.topic,
            status=row.status,
            created_at=row.created_at,
            concepts=len(row.concepts),
            learned=learned,
            current_title=current,
            lessons_to_goal=to_goal,
            recommended_to_goal=recommended,
            last_studied_at=last_studied,
        )

    def get(self, curriculum_id: uuid.UUID) -> CurriculumView:
        """A map as it stands. Only reads (review B3, B4): it's polled while a map grows."""
        ctx = self._map(curriculum_id, active=False)
        if ctx.curriculum.status in (CurriculumStatus.GENERATING, CurriculumStatus.FAILED):
            view = curriculum_view(ctx.curriculum, None, None, None, self._clock())
            if generation_stalled(ctx.curriculum, self._clock()):
                # Shown as failed; the row is marked at the next startup sweep.
                view = replace(view, status=CurriculumStatus.FAILED, error=INTERRUPTED.value)
            return view
        pending = self._repo.pending_lesson(curriculum_id)
        return curriculum_view(
            ctx.curriculum,
            ctx.graph,
            ctx.learner,
            pending.concept_key if pending else None,
            self._clock(),
        )

    def approve(self, curriculum_id: uuid.UUID, branch_mode: str) -> CurriculumView:
        curriculum = self._map(curriculum_id, active=False).curriculum
        if curriculum.status is not CurriculumStatus.DRAFT:
            raise Conflict(ErrorCode.MAP_NOT_READY_TO_APPROVE)
        curriculum.branch_mode = branch_mode_of(branch_mode)
        curriculum.status = CurriculumStatus.ACTIVE
        self._session.commit()
        return self.get(curriculum_id)

    def update_settings(
        self,
        curriculum_id: uuid.UUID,
        branch_mode: str | None = None,
        resource_links: str | None = None,
        complexity: str | None = None,
        review_mode: str | None = None,
        review_limit: int | None = None,  # 0: no limit; None: unchanged
    ) -> CurriculumView:
        curriculum = self._map(curriculum_id, active=False).curriculum
        if review_mode is not None:
            if review_mode not in set(ReviewMode):
                raise InvalidInput(ErrorCode.UNKNOWN_OPTION, field="reviews")
            curriculum.review_mode = review_mode
        if review_limit is not None:
            limit = review_limit or None
            if limit not in REVIEW_LIMITS:
                raise InvalidInput(ErrorCode.UNKNOWN_OPTION, field="reviews a day")
            curriculum.review_limit = limit
        if branch_mode is not None:
            curriculum.branch_mode = branch_mode_of(branch_mode)
        if resource_links is not None:
            if resource_links not in get_args(LinkSource):
                raise InvalidInput(ErrorCode.UNKNOWN_OPTION, field="link source")
            curriculum.resource_links = resource_links
        if complexity is not None:
            if complexity not in set(Complexity):
                raise InvalidInput(ErrorCode.UNKNOWN_OPTION, field="lesson depth")
            curriculum.complexity = complexity  # applies to the next lesson or question
        self._session.commit()
        return self.get(curriculum_id)

    def delete(self, curriculum_id: uuid.UUID) -> None:
        curriculum = self._map(curriculum_id, active=False).curriculum
        record_security(
            self._session,
            SecurityKind.MAP_DELETED,
            self._owner,
            self._clock(),
            curriculum=str(curriculum.id),
        )
        self._session.delete(curriculum)
        self._session.commit()

    def snapshot(self, curriculum_id: uuid.UUID) -> dict:
        """The learner's situation right now, saved with a dev note (TECH_SPEC D20)."""
        ctx = self._map(curriculum_id, active=False)
        curriculum = ctx.curriculum
        snapshot: dict = {
            "topic": curriculum.topic,
            "status": curriculum.status.value,
            "branch_mode": curriculum.branch_mode,
            "review_mode": curriculum.review_mode,
            "review_limit": curriculum.review_limit,
            "focus": curriculum.focus_concept,
            "focus_area": curriculum.focus_area,
            "probe_results": curriculum.probe_results,
        }
        pending = self._repo.pending_lesson(curriculum_id)
        if pending is not None:
            snapshot["open_session"] = {
                "lesson_id": str(pending.id),
                "concept": pending.concept_key,
                "reason": pending.reason,
                "gaps": pending.gaps,
                "follow_ups": pending.follow_ups,
                "messages": pending.messages,
            }
        if curriculum.status in (CurriculumStatus.DRAFT, CurriculumStatus.ACTIVE):
            views = concept_views(ctx.graph, ctx.learner, self._clock())
            snapshot["concepts"] = {v.key: v.status for v in views}
        return snapshot


def branch_mode_of(mode: str) -> str:
    if mode not in get_args(BranchMode):
        raise InvalidInput(ErrorCode.UNKNOWN_OPTION, field="branching")
    return mode


def clean(text: str, field: str, max_length: int, allow_empty: bool = False) -> str:
    text = text.strip()
    if not text and not allow_empty:
        raise InvalidInput(ErrorCode.EMPTY_TEXT, field=field)
    if len(text) > max_length:
        raise InvalidInput(ErrorCode.TEXT_TOO_LONG, field=field, max_length=max_length)
    return text
