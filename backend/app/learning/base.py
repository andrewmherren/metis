"""What every use case shares: its dependencies, and a per-request context (TECH_SPEC D31).

Transactions (TECH_SPEC D31): a request reads what it needs, then `end_read()` closes the
transaction before any model call, so no connection or row lock is held for the 10-60
seconds an LLM can take. The results are written in a short new transaction afterwards.
"""

import uuid
from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta
from functools import cached_property
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from app.accounts import VISITOR, Principal
from app.audit.context import set_ids
from app.engine import ConceptGraph, LearnerModel, LoadReading, PathContext, PickerState, Reason
from app.learning.mapping import graph_from_rows
from app.learning.policies import LearningPolicies
from app.learning.repository import Repository
from app.models import CurriculumRow
from app.tutor import Tutor

Clock = Callable[[], datetime]
SessionFactory = Callable[[], AbstractContextManager[Session]]

GAUGE_HISTORY = timedelta(days=30)  # enough sessions for the learner's own baseline


class Gauge:
    """The learning gauge for this request, read at most once (TECH_SPEC D26)."""

    def __init__(self, repo: Repository, policies: LearningPolicies, clock: Clock) -> None:
        self._repo, self._policies, self._clock = repo, policies, clock
        self._reading: LoadReading | None = None

    def reading(self) -> LoadReading:
        if self._reading is None:
            now = self._clock()
            events = self._repo.study_events(now - GAUGE_HISTORY)
            self._reading = self._policies.gauge.read(events, now)
        return self._reading

    def invalidate(self) -> None:
        """After recording a study event, the next read should include it."""
        self._reading = None


@dataclass(frozen=True)
class Day:
    """Today, as a calendar day in the app's time zone (ANALYTICS_TIME_ZONE): the daily
    review limit counts within it (TECH_SPEC D73), as the engagement charts do (D70)."""

    start: datetime
    end: datetime

    @classmethod
    def of(cls, now: datetime, zone: ZoneInfo) -> "Day":
        local = now.astimezone(zone)
        start = datetime.combine(local.date(), time(), zone)
        end = datetime.combine(local.date() + timedelta(days=1), time(), zone)
        return cls(start.astimezone(UTC), end.astimezone(UTC))


class MapContext:
    """A curriculum with its graph, learner model and picker state, each loaded once."""

    def __init__(self, repo: Repository, curriculum: CurriculumRow, gauge: Gauge, day: Day) -> None:
        self._repo, self._gauge, self._day = repo, gauge, day
        self.curriculum = curriculum
        self.id: uuid.UUID = curriculum.id

    @cached_property
    def graph(self) -> ConceptGraph:
        return graph_from_rows(self.curriculum)

    @cached_property
    def learner(self) -> LearnerModel:
        return self._repo.learner(self.id)

    @cached_property
    def picker_state(self) -> PickerState:
        return PickerState(
            focus_concept=self.curriculum.focus_concept,
            probe_results=dict(self.curriculum.probe_results),
            path=PathContext(
                focus_area=self.curriculum.focus_area,
                last_concept=self._repo.last_finished_concept(self.id),
            ),
            lessons_since_verification=self._repo.lessons_since_last(self.id, Reason.VERIFY),
            lessons_since_retrieval=self._repo.lessons_since_last(self.id, Reason.RETRIEVAL),
            load_zone=self._gauge.reading().zone,
            last_reason=self._repo.last_finished_reason(self.id),
            reviews_today=self._repo.reviews_finished_since(self.id, self._day.start),
        )

    @property
    def day(self) -> Day:
        return self._day

    def forget_learner(self) -> None:
        """Drop cached state so the next access reloads it (e.g. in a new transaction)."""
        for name in ("learner", "picker_state"):
            self.__dict__.pop(name, None)


class UseCase:
    """Base for the use-case classes: one instance per request."""

    def __init__(
        self,
        session: Session,
        tutor: Tutor,
        clock: Clock,
        policies: LearningPolicies,
        principal: Principal = VISITOR,
    ) -> None:
        self._session = session
        self._tutor = tutor
        self._clock = clock
        self._policies = policies
        self._principal = principal
        self._owner = principal.learner_id
        self._repo = Repository(session, self._owner)
        self._gauge = Gauge(self._repo, policies, clock)

    def _map(self, curriculum_id: uuid.UUID, *, active: bool = True) -> MapContext:
        """Load a curriculum for this request and tag the audit trail with it."""
        repo = self._repo
        curriculum = (
            repo.active_curriculum(curriculum_id) if active else repo.curriculum(curriculum_id)
        )
        set_ids(curriculum_id=curriculum.id)
        day = Day.of(self._clock(), ZoneInfo(self._policies.time_zone))
        return MapContext(repo, curriculum, self._gauge, day)

    def _sibling[T: "UseCase"](self, cls: type[T]) -> T:
        """Another use case for the same request and learner."""
        return cls(self._session, self._tutor, self._clock, self._policies, self._principal)

    def _end_read(self) -> None:
        """Close the read transaction before a slow call (nothing is pending to write)."""
        self._session.commit()
