"""Background work behind one interface (review A4; TECH_SPEC D18).

Routes submit a `Job`, plain data naming what to do and for which map. Today
`AfterResponse` runs it in this server once the response is sent (FastAPI background
tasks): simple, but a restart loses it. Generation recovers through its heartbeat, and
scoring and reassessment are refinements. Stage 2 swaps in a real queue (SQS and a worker)
without touching the routes: the worker reads each job and hands it to the same JobRunner.
"""

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

from app.domain import AuditLevel
from app.learning.background import CurriculumGenerator, CurriculumScorer, Reassessor
from app.learning.base import Clock, SessionFactory
from app.models import CurriculumRow
from app.tutor import Tutor


class JobKind(StrEnum):
    GENERATE_MAP = "generate_map"  # CurriculumGenerator
    SCORE_MAP = "score_map"  # CurriculumScorer: older maps without scores
    REASSESS = "reassess"  # Reassessor: continuous placement after a lesson (D24)


@dataclass(frozen=True, slots=True)
class Job:
    kind: JobKind
    curriculum_id: uuid.UUID
    audit_level: AuditLevel | None = None  # the learner's level, carried into the job


class JobQueue(Protocol):
    def submit(self, job: Job) -> None: ...


_WORKERS = {
    JobKind.GENERATE_MAP: CurriculumGenerator,
    JobKind.SCORE_MAP: CurriculumScorer,
    JobKind.REASSESS: Reassessor,
}


class JobRunner:
    """Runs one job, on behalf of the map's owner: their model profile, their budget.

    Everything comes from the job's data and the database, not the request that submitted
    it, so the same runner works in a separate worker process."""

    def __init__(
        self,
        session_factory: SessionFactory,
        tutor_for_owner: Callable[[uuid.UUID | None], Tutor],
        clock: Clock,
    ) -> None:
        self._session_factory = session_factory
        self._tutor_for_owner = tutor_for_owner
        self._clock = clock

    def run(self, job: Job) -> None:
        with self._session_factory() as session:
            curriculum = session.get(CurriculumRow, job.curriculum_id)
            owner = curriculum.owner_id if curriculum else None
            session.commit()
        if curriculum is None:
            return
        tutor = self._tutor_for_owner(owner)
        worker = _WORKERS[job.kind](self._session_factory, tutor, self._clock)
        worker.run(job.curriculum_id, job.audit_level)


class AfterResponse:
    """In-process: each job runs in this server after the response is sent, via a
    scheduler such as FastAPI's BackgroundTasks.add_task."""

    def __init__(self, schedule: Callable[..., None], runner: JobRunner) -> None:
        self._schedule = schedule
        self._runner = runner

    def submit(self, job: Job) -> None:
        self._schedule(self._runner.run, job)
