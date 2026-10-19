"""Background work: drawing a new map, scoring older maps (TECH_SPEC D31), and revising
placement after a lesson (continuous placement, TECH_SPEC D24).

All run outside the request (FastAPI background tasks until Stage 2's job queue, D18) with
their own database sessions. None may leave a map stuck:
- Generation always ends in "draft" or "failed", even on an unexpected error, and touches a
  heartbeat as concepts stream in. A map whose heartbeat goes quiet (the process died or
  reloaded mid-generation) shows as failed to anyone looking, and the next startup draws it
  again from the start (`resume_interrupted_generation`, D66): a deploy shouldn't cost a
  learner their new map.
- Scoring claims the map in the database first, so it runs at most once at a time across
  any number of processes.
- Reassessment is a refinement: if it fails, nothing changes and learning carries on.
"""

import logging
import uuid
from datetime import datetime, timedelta
from typing import cast

from sqlalchemy import CursorResult, delete, or_, select, update
from sqlalchemy.orm import Session

from app import audit
from app.audit.context import bind
from app.domain import AuditLevel, CurriculumStatus
from app.engine import Concept, GraphError, place
from app.errors import ErrorCode
from app.learning.base import Clock, SessionFactory
from app.learning.mapping import concept_row, concept_rows, graph_from_rows
from app.learning.presenters import needs_scoring
from app.learning.repository import ANY_OWNER, Repository
from app.llm import LLMError, LLMRefusalError
from app.models import ConceptRow, CurriculumRow, LessonRow
from app.tutor import SessionEvidence, Tutor

logger = logging.getLogger(__name__)

STALE_AFTER = timedelta(minutes=3)  # no streamed concept for this long: generation died
SCORING_CLAIM = timedelta(minutes=5)  # a claim older than this is abandoned
INTERRUPTED = ErrorCode.GENERATION_INTERRUPTED
RECENT_SESSIONS = 6  # evidence for a reassessment: the latest sessions taken part in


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
                code = (
                    ErrorCode.GENERATION_DECLINED
                    if isinstance(exc, LLMRefusalError)
                    else ErrorCode.GENERATION_FAILED
                )
                _fail(session, curriculum_id, code)
                audit.record(
                    audit.Kind.GENERATION,
                    "Map generation failed",
                    data={"error": type(exc).__name__, "code": code.value},
                    sensitive={"message": str(exc)},
                )
                if not isinstance(exc, LLMError | GraphError):  # expected failures
                    logger.exception("Map generation failed unexpectedly")
                else:
                    logger.warning("Map generation failed: %s", exc)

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
                data={"concepts_discarded": sorted(streamed)},
                sensitive={"error": error},
            )
            streamed.clear()
            curriculum.concepts.clear()
            curriculum.generation_heartbeat_at = self._clock()
            session.commit()

        audit.record(audit.Kind.GENERATION, "Map generation started", sensitive={"topic": topic})

        def on_title(title: str) -> None:
            curriculum.title = title

        graph = self._tutor.generate_concept_graph(topic, on_concept, on_restart, on_title)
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


def _fail(session: Session, curriculum_id: uuid.UUID, error: ErrorCode) -> None:
    session.execute(
        update(CurriculumRow)
        .where(
            CurriculumRow.id == curriculum_id,
            CurriculumRow.status == CurriculumStatus.GENERATING,
        )
        .values(status=CurriculumStatus.FAILED, error=error.value)
    )
    session.commit()


def generation_stalled(curriculum: CurriculumRow, now: datetime) -> bool:
    """Still "generating", but the heartbeat went quiet: the process died or reloaded."""
    beat = curriculum.generation_heartbeat_at
    return curriculum.status is CurriculumStatus.GENERATING and (
        beat is None or beat < now - STALE_AFTER
    )


def resume_interrupted_generation(session: Session, started: datetime) -> list[uuid.UUID]:
    """Maps left "generating" by a process that's gone, claimed to be drawn again from the
    start: their partial concepts removed, their heartbeat set to now. Returns their ids.

    There's one API process (TECH_SPEC D41), so a heartbeat from before this one `started`
    belongs to a process that died, reloaded or was replaced in a deploy."""
    stalled = or_(
        CurriculumRow.generation_heartbeat_at.is_(None),
        CurriculumRow.generation_heartbeat_at < started,
    )
    ids = list(
        session.scalars(
            select(CurriculumRow.id)
            .where(CurriculumRow.status == CurriculumStatus.GENERATING, stalled)
            .with_for_update(skip_locked=True)
        )
    )
    if ids:
        session.execute(delete(ConceptRow).where(ConceptRow.curriculum_id.in_(ids)))
        session.execute(
            update(CurriculumRow)
            .where(CurriculumRow.id.in_(ids))
            .values(generation_heartbeat_at=started, title=None)
        )
    session.commit()
    return ids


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
            curriculum = session.get(CurriculumRow, curriculum_id)
            if curriculum is None or not needs_scoring(curriculum):
                return  # the usual case: checked before claiming, so it's one read
            session.commit()
            if not self._claim(session, curriculum_id):
                return  # someone else is scoring it
            session.refresh(curriculum)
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


class Reassessor:
    """Continuous placement (TECH_SPEC D24): once a lesson is learned, revise which concepts
    are skipped ahead and how each is prioritized, from what the learner's recent sessions
    showed. The one-time placement assessment does the same from a conversation."""

    def __init__(self, session_factory: SessionFactory, tutor: Tutor, clock: Clock) -> None:
        self._session_factory = session_factory
        self._tutor = tutor
        self._clock = clock

    def run(self, curriculum_id: uuid.UUID, audit_level: AuditLevel | None = None) -> None:
        with (
            bind(curriculum_id=curriculum_id, level=audit_level),
            self._session_factory() as session,
        ):
            repo = Repository(session, ANY_OWNER)  # a job, on a map a request checked
            curriculum = session.get(CurriculumRow, curriculum_id)
            if curriculum is None or curriculum.status is not CurriculumStatus.ACTIVE:
                return
            graph, topic = graph_from_rows(curriculum), curriculum.topic
            learner = repo.learner(curriculum_id)
            standings = {
                c.id: (learner.standing(c.id).value, learner.state(c.id).priority_adjustment)
                for c in graph
            }
            sessions = repo.recent_sessions(curriculum_id, RECENT_SESSIONS)
            evidence = [_evidence(row) for row in reversed(sessions)]
            pending = repo.pending_lesson(curriculum_id)
            # A concept still being learned: never skip it, or anything that builds on it.
            in_progress = (
                pending.concept_key
                if pending and pending.concept_key not in learner.cleared()
                else None
            )
            session.commit()  # no transaction open while the model thinks
            try:
                result = self._tutor.reassess(graph, topic, standings, evidence)
            except Exception as exc:
                audit.record(
                    audit.Kind.ERROR,
                    "Reassessment failed",
                    data={"error": type(exc).__name__},
                    sensitive={"message": str(exc)},
                )
                if not isinstance(exc, LLMError):
                    logger.exception("Reassessment failed unexpectedly")
                return

            known = [
                cid
                for cid in result.known_concept_ids
                if in_progress is None
                or (cid != in_progress and in_progress not in graph.ancestors_of(cid))
            ]
            learner = repo.learner(curriculum_id)  # fresh: a reply may have landed meanwhile
            placed = place(graph, learner, known)
            for nudge in result.nudges:
                learner.adjust_priority(nudge.concept_id, nudge.factor)
            repo.save_learner(curriculum_id, learner)
            session.commit()
            audit.record(
                audit.Kind.RESULT,
                f"Reassessed placement: {len(placed)} skipped, {len(result.nudges)} nudged",
                data={
                    "judged_known": result.known_concept_ids,
                    "skipped": placed,
                    "nudges": {n.concept_id: n.factor for n in result.nudges},
                    "sessions": len(evidence),
                },
                # The model's reasons paraphrase the learner's answers (review S7).
                sensitive={
                    "note": result.note,
                    "nudge_reasons": {n.concept_id: n.reason for n in result.nudges},
                },
            )


def _evidence(row: LessonRow) -> SessionEvidence:
    learner = [m for m in row.messages if m["role"] == "learner"]
    return SessionEvidence(
        concept_id=row.concept_key,
        reason=row.reason,
        score=row.score,
        misconceptions=tuple(row.misconceptions or ()),
        answers=tuple(m["text"] for m in learner if m["mode"] == "answer"),
        questions=tuple(m["text"] for m in learner if m["mode"] == "ask"),
    )
