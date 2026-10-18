"""Background work: drawing a new map, and scoring older maps (code review #5).

Both run outside the request (FastAPI background tasks until Stage 2's job queue, D18) with
their own database sessions. Neither may leave a map stuck:
- Generation always ends in "draft" or "failed", even on an unexpected error, and touches a
  heartbeat as concepts stream in. A map whose heartbeat goes quiet (the process died or
  reloaded mid-generation) is marked failed by `fail_stale_generation`, on startup and
  whenever someone looks at it.
- Scoring claims the map in the database first, so it runs at most once at a time across
  any number of processes.
"""

import logging
import uuid
from datetime import datetime, timedelta
from typing import cast

from sqlalchemy import CursorResult, or_, update
from sqlalchemy.orm import Session

from app import audit
from app.audit.context import bind
from app.domain import AuditLevel, CurriculumStatus
from app.engine import Concept, GraphError
from app.learning.base import Clock, SessionFactory
from app.learning.mapping import concept_row, concept_rows, graph_from_rows
from app.learning.presenters import needs_scoring
from app.llm import LLMError
from app.models import CurriculumRow
from app.tutor import Tutor

logger = logging.getLogger(__name__)

STALE_AFTER = timedelta(minutes=3)  # no streamed concept for this long: generation died
SCORING_CLAIM = timedelta(minutes=5)  # a claim older than this is abandoned
INTERRUPTED = "Drawing the map was interrupted. Please try again."


class CurriculumGenerator:
    """Builds a curriculum's map, saving concepts as they stream in so the UI can show the
    map growing."""

    def __init__(self, session_factory: SessionFactory, tutor: Tutor, clock: Clock) -> None:
        self._session_factory = session_factory
        self._tutor = tutor
        self._clock = clock

    def run(self, curriculum_id: uuid.UUID, audit_level: AuditLevel | None = None) -> None:
        with (
            bind(curriculum_id=curriculum_id, level=audit_level),
            self._session_factory() as session,
        ):
            curriculum = session.get(CurriculumRow, curriculum_id)
            if curriculum is None:
                return
            topic = curriculum.topic
            session.commit()  # no transaction open while the model thinks
            try:
                self._generate(session, curriculum, topic)
            except Exception as exc:
                session.rollback()
                _fail(session, curriculum_id, str(exc) or type(exc).__name__)
                audit.record(
                    audit.Kind.GENERATION, "Map generation failed", data={"error": str(exc)}
                )
                if not isinstance(exc, LLMError | GraphError):  # expected failures
                    logger.exception("Map generation failed unexpectedly")

    def _generate(self, session: Session, curriculum: CurriculumRow, topic: str) -> None:
        streamed: set[str] = set()

        def on_concept(concept: Concept) -> None:
            if concept.id in streamed:
                return
            streamed.add(concept.id)
            curriculum.concepts.append(concept_row(concept, len(streamed)))
            curriculum.generation_heartbeat_at = self._clock()
            session.commit()

        def on_restart(error: str) -> None:
            audit.record(
                audit.Kind.GENERATION,
                f"Map invalid after {len(streamed)} concepts; regenerating",
                data={"error": error, "concepts_discarded": sorted(streamed)},
            )
            streamed.clear()
            curriculum.concepts.clear()
            curriculum.generation_heartbeat_at = self._clock()
            session.commit()

        audit.record(audit.Kind.GENERATION, "Map generation started", data={"topic": topic})
        graph = self._tutor.generate_concept_graph(topic, on_concept, on_restart)
        # Replace streamed rows with the validated graph (final teaching order).
        curriculum.concepts.clear()
        session.flush()
        curriculum.concepts = concept_rows(graph)
        curriculum.status = CurriculumStatus.DRAFT
        session.commit()
        audit.record(
            audit.Kind.GENERATION,
            f"Map ready: {len(graph)} concepts",
            data={
                "concepts": [
                    {"key": c.id, "area": c.area, "prerequisites": sorted(c.prerequisites)}
                    for c in graph
                ]
            },
        )


def _fail(session: Session, curriculum_id: uuid.UUID, error: str) -> None:
    session.execute(
        update(CurriculumRow)
        .where(
            CurriculumRow.id == curriculum_id,
            CurriculumRow.status == CurriculumStatus.GENERATING,
        )
        .values(status=CurriculumStatus.FAILED, error=error)
    )
    session.commit()


def fail_stale_generation(session: Session, now: datetime) -> int:
    """Mark maps whose generation went quiet as failed; returns how many."""
    result = cast(
        CursorResult,
        session.execute(
            update(CurriculumRow)
            .where(
                CurriculumRow.status == CurriculumStatus.GENERATING,
                or_(
                    CurriculumRow.generation_heartbeat_at.is_(None),
                    CurriculumRow.generation_heartbeat_at < now - STALE_AFTER,
                ),
            )
            .values(status=CurriculumStatus.FAILED, error=INTERRUPTED)
        ),
    )
    session.commit()
    return result.rowcount


class CurriculumScorer:
    """One-time scoring for maps made before importance/goal scores existed (TECH_SPEC D24)."""

    def __init__(self, session_factory: SessionFactory, tutor: Tutor, clock: Clock) -> None:
        self._session_factory = session_factory
        self._tutor = tutor
        self._clock = clock

    def run(self, curriculum_id: uuid.UUID, audit_level: AuditLevel | None = None) -> None:
        with (
            bind(curriculum_id=curriculum_id, level=audit_level),
            self._session_factory() as session,
        ):
            if not self._claim(session, curriculum_id):
                return  # someone else is scoring it
            curriculum = session.get(CurriculumRow, curriculum_id)
            if curriculum is None or not needs_scoring(curriculum):
                return
            graph, topic = graph_from_rows(curriculum), curriculum.topic
            session.commit()  # no transaction open while the model thinks
            try:
                scores = self._tutor.score_concepts(graph, topic)
            except Exception:
                curriculum.scoring_claimed_at = None  # unscored maps still work; retry later
                session.commit()
                return
            for row in curriculum.concepts:
                row.importance, row.goal_relevance = scores.get(row.key, (3, 3))
            curriculum.scoring_claimed_at = None
            session.commit()
            audit.record(audit.Kind.GENERATION, f"Scored {len(scores)} concepts on an older map")

    def _claim(self, session: Session, curriculum_id: uuid.UUID) -> bool:
        now = self._clock()
        result = cast(
            CursorResult,
            session.execute(
                update(CurriculumRow)
                .where(
                    CurriculumRow.id == curriculum_id,
                    or_(
                        CurriculumRow.scoring_claimed_at.is_(None),
                        CurriculumRow.scoring_claimed_at < now - SCORING_CLAIM,
                    ),
                )
                .values(scoring_claimed_at=now)
            ),
        )
        session.commit()
        return bool(result.rowcount)
