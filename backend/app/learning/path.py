"""The learning path: what's next, choosing a branch, starting anywhere, moving on.

The engine decides; this module loads what it needs, asks, and opens the session it picked.
"""

import uuid
from dataclasses import dataclass, replace

from sqlalchemy.exc import IntegrityError

from app import audit
from app.domain import Complexity, Message
from app.engine import (
    Choice,
    Concept,
    LearnerModel,
    NextStep,
    PathPolicies,
    PickerState,
    Reason,
    Rest,
    ReviewMode,
    Standing,
    Zone,
    is_quick_check,
    peek_after,
    pick_next_concept,
    priorities,
    suggest,
)
from app.engine import gaps as uncovered_prerequisites
from app.errors import ErrorCode
from app.learning.base import MapContext, UseCase
from app.learning.checks import new_progress
from app.learning.curricula import Curricula
from app.learning.errors import NotFound
from app.learning.mapping import concept_from_row
from app.learning.presenters import concept_views, session_view
from app.learning.repository import messages
from app.learning.views import (
    ChoiceView,
    CurriculumView,
    NextResult,
    PastSession,
    RestView,
    RevisitView,
    SessionView,
    UpNext,
    WhyCode,
)
from app.llm.research import Source
from app.models import CurriculumRow, LessonRow
from app.tutor import citations


@dataclass(frozen=True)
class _Prepared:
    """A session's content, written by the tutor before anything is saved."""

    step: NextStep
    why: WhyCode
    question: str
    explanation: str | None = None
    example: str | None = None
    new_terms: tuple[str, ...] = ()
    gaps: tuple[str, ...] = ()
    released: tuple[uuid.UUID, ...] = ()  # parked questions this lesson answers
    sources: tuple[Source, ...] = ()  # what the lesson cites (TECH_SPEC D33)
    sources_failed: bool = False  # the web search failed: no sources this time (D88)
    level: Complexity = Complexity.MEDIUM  # the map's level it was written at (D54)
    key_points: tuple[str, ...] = ()  # what its check asks about, one question each (D65)


class Path(UseCase):
    def next(self, curriculum_id: uuid.UUID) -> NextResult:
        """The unfinished session if there is one; otherwise whatever the engine picks.

        Returns a `ChoiceView` when the learner should pick a direction, or None when
        everything is passed and nothing is due.
        """
        ctx = self._map(curriculum_id)
        pending = self._repo.pending_lesson(curriculum_id)
        if pending is not None:
            return self.session_view(ctx, pending)

        state = ctx.picker_state
        step = pick_next_concept(ctx.graph, ctx.learner, self._clock(), state, self._path(ctx))
        if step is None:
            _audit_decision("Nothing left to teach", ctx, state)
            return None
        if isinstance(step, Rest):
            # Today's reviews are done: more when the day ends. Otherwise the next review.
            next_at = ctx.day.end if step.limit_reached else step.next_review
            _audit_decision(
                "Rest: today's reviews are done" if step.limit_reached else "Rest until a review",
                ctx,
                state,
                next_at=next_at.isoformat() if next_at else None,
            )
            return RestView(step.limit_reached, next_at)
        if isinstance(step, Choice):
            _audit_decision(
                f"Asked the learner to choose: {', '.join(step.options)}",
                ctx,
                state,
                options=list(step.options),
            )
            views = {v.key: v for v in concept_views(ctx.graph, ctx.learner, self._clock())}
            suggestion = suggest(
                ctx.graph, ctx.learner, step.options, priorities(ctx.graph, ctx.learner)
            )
            return ChoiceView(
                [replace(views[key], tags=suggestion.tags[key]) for key in step.options],
                suggested=suggestion.concept_id,
                suggestion_target=suggestion.target_id,
                suggestion_target_title=ctx.graph[suggestion.target_id].title,
            )
        why = why_code(step, ctx.curriculum.focus_concept, state.load_zone)
        lesson = self._open(ctx, self._prepare(ctx, step, why))
        _audit_decision(
            f"Next: {step.concept_id} ({step.reason.value})",
            ctx,
            state,
            lesson_id=lesson.id,
            concept=step.concept_id,
            reason=step.reason.value,
            gaps=lesson.gaps,
            why=lesson.why,
        )
        return self.session_view(ctx, lesson)

    def choose(self, curriculum_id: uuid.UUID, concept_key: str) -> NextResult:
        """The learner picked a direction at a fork."""
        ctx = self._map(curriculum_id)
        set_focus(ctx.curriculum, concept(ctx.curriculum, concept_key))
        self._session.commit()
        audit.record(
            audit.Kind.ACTION, f"Chose branch: {concept_key}", data={"concept": concept_key}
        )
        return self.next(curriculum_id)

    def start_concept(self, curriculum_id: uuid.UUID, concept_key: str) -> NextResult:
        """The learner clicked a concept on the map because they want to learn it.

        Passed concepts get a practice check. Anything else becomes the focus: the picker
        probes only the prerequisites needed to pitch it, then teaches it (TECH_SPEC D19).
        """
        ctx = self._map(curriculum_id)
        target = concept(ctx.curriculum, concept_key)
        standing = ctx.learner.standing(target.id)
        audit.record(
            audit.Kind.ACTION,
            f"Clicked {target.id} ({standing.value})",
            data={"concept": target.id, "standing": standing.value},
        )
        if standing is not Standing.PASSED:
            self._repo.abandon_pending(curriculum_id, self._clock())
            set_focus(ctx.curriculum, target)
            self._session.commit()
            return self.next(curriculum_id)

        prepared = self._prepare(ctx, NextStep(target.id, Reason.REVIEW), WhyCode.PRACTICE)
        self._repo.abandon_pending(curriculum_id, self._clock())
        set_focus(ctx.curriculum, target)
        lesson = self._open(ctx, prepared)
        return self.session_view(ctx, lesson)

    def revisit(self, curriculum_id: uuid.UUID, concept_key: str) -> RevisitView:
        """A learned concept as the learner left it: its lesson and the checks since.

        Only reads: the session in progress (if any) stays open for when they go back.
        """
        ctx = self._map(curriculum_id)
        concept(ctx.curriculum, concept_key)
        sessions = [
            row
            for row in self._repo.finished_lessons(curriculum_id, concept_key)
            if any(m["role"] == "learner" for m in row.messages) or row.explanation
        ]
        taught = [row for row in sessions if not is_quick_check(Reason(row.reason))]
        lesson = taught[-1] if taught else None
        audit.record(
            audit.Kind.ACTION,
            f"Revisited {concept_key}",
            data={"concept": concept_key, "sessions": len(sessions), "taught": lesson is not None},
        )
        return RevisitView(
            lesson=self.session_view(ctx, lesson) if lesson else None,
            earlier=[
                PastSession(
                    reason=Reason(row.reason),
                    finished_at=row.finished_at,  # type: ignore[arg-type]  (finished rows)
                    messages=messages(row.messages),
                    passed=row.passed,
                )
                for row in sessions
                if row is not lesson
            ],
        )

    def move_on(self, curriculum_id: uuid.UUID, concept_key: str) -> CurriculumView:
        """Advance past a concept that wasn't passed (shown as "keep practicing")."""
        ctx = self._map(curriculum_id)
        concept(ctx.curriculum, concept_key)
        learner = ctx.learner
        before = learner.standing(concept_key)
        learner.move_on(concept_key)
        self._repo.save_learner(curriculum_id, learner)
        pending = self._repo.pending_lesson(curriculum_id)
        if pending is not None and pending.concept_key == concept_key:
            pending.finished_at = self._clock()
        audit.record(
            audit.Kind.ACTION,
            f"Moved on from {concept_key}",
            data={"concept": concept_key, "before": before, "after": learner.standing(concept_key)},
        )
        if ctx.curriculum.focus_concept == concept_key:
            set_focus(ctx.curriculum, None)
        self._session.commit()
        return self._sibling(Curricula).get(curriculum_id)

    # --- shared with lessons ---

    def session_view(self, ctx: MapContext, lesson: LessonRow) -> SessionView:
        reason = Reason(lesson.reason)
        teaching = not is_quick_check(reason) and lesson.finished_at is None
        return session_view(
            lesson,
            ctx.graph,
            ctx.learner,
            self._policies.session,
            self._policies.checks,
            self.up_next(ctx, lesson.concept_key) if teaching else None,
        )

    def up_next(self, ctx: MapContext, concept_key: str) -> UpNext:
        """Where "Next lesson" (or "Move on anyway") would lead from here."""
        step = peek_after(
            ctx.graph, ctx.learner, self._clock(), concept_key, ctx.picker_state, self._path(ctx)
        )
        if step is None:
            return UpNext("done")
        if isinstance(step, Rest):
            return UpNext("rest")
        if isinstance(step, Choice):
            return UpNext("choice", options=tuple(step.options))
        return UpNext("lesson", step.concept_id, step.reason)

    # --- opening a session ---

    def _path(self, ctx: MapContext) -> PathPolicies:
        course = ctx.curriculum
        return self._policies.path.for_course(
            course.branch_mode,  # type: ignore[arg-type]
            ReviewMode(course.review_mode),
            course.review_limit,
        )

    def _prepare(self, ctx: MapContext, step: NextStep, why: WhyCode) -> _Prepared:
        """Have the tutor write the session. Reads first, then calls the model with no
        transaction open (TECH_SPEC D31)."""
        graph, learner, key = ctx.graph, ctx.learner, step.concept_id
        cleared, level = learner.cleared(), Complexity(ctx.curriculum.complexity)
        if is_quick_check(step.reason):
            self._end_read()
            question = self._tutor.write_check_question(graph, key, cleared, level)
            return _Prepared(step, why, question, level=level)
        parked = self._repo.parked_questions(ctx.id, key)
        missing = uncovered_prerequisites(graph, learner, key)
        questions = [p.question for p in parked]
        released = tuple(p.id for p in parked)
        topic = ctx.curriculum.topic
        self._end_read()
        lookup = self._tutor.find_lesson_sources(graph, key, topic, level)
        found = lookup.sources
        content = self._tutor.write_lesson(
            graph, key, cleared, questions, missing, level, sources=found
        )
        (explanation, example), cited = citations.cite(
            [content.explanation, content.example], [], found
        )
        return _Prepared(
            step,
            why,
            content.check_question,
            explanation,
            example,
            tuple(content.new_terms),
            tuple(missing),
            released,
            tuple(cited),
            lookup.failed,
            level,
            tuple(content.key_points),
        )

    def _open(self, ctx: MapContext, prepared: _Prepared) -> LessonRow:
        """Save a prepared session. If a concurrent request opened one first (the
        one_open_lesson_per_curriculum index), return that one instead."""
        now = self._clock()
        lesson = LessonRow(
            curriculum_id=ctx.id,
            concept_key=prepared.step.concept_id,
            reason=prepared.step.reason.value,
            why=prepared.why.value,
            explanation=prepared.explanation,
            example=prepared.example,
            new_terms=list(prepared.new_terms),
            gaps=list(prepared.gaps),
            sources=[source.to_json() for source in prepared.sources],
            sources_failed=prepared.sources_failed,
            messages=[Message("tutor", prepared.question).to_json()],
            level=prepared.level.value,
            check_progress=new_progress(list(prepared.key_points), prepared.question),
            created_at=now,
            follow_ups=0,
            round_start=0,
        )
        self._session.add(lesson)
        self._repo.release_parked(prepared.released, now)
        try:
            self._session.commit()
        except IntegrityError:
            self._session.rollback()
            existing = self._repo.pending_lesson(ctx.id)
            if existing is None:
                raise
            return existing
        return lesson


def why_code(step: NextStep, focus: str | None, zone: Zone) -> WhyCode:
    match step.reason:
        case Reason.NEW if focus == step.concept_id:
            return WhyCode.CHOSEN
        case Reason.NEW:
            return WhyCode.NEXT_IN_AREA
        case Reason.CONTINUE:
            return WhyCode.CONTINUE
        case Reason.REVIEW:
            return WhyCode.REVIEW
        case Reason.VERIFY:
            return WhyCode.VERIFY
        case Reason.PROBE:
            return WhyCode.PROBE
        case Reason.RETRIEVAL if zone is not Zone.GREEN:
            return WhyCode.RETRIEVAL_RESET
        case Reason.RETRIEVAL:
            return WhyCode.RETRIEVAL
    raise ValueError(f"No reason code for {step.reason}")


def set_focus(curriculum: CurriculumRow, target: Concept | None) -> None:
    """Point the learner at a concept (or clear the focus); probing starts afresh."""
    curriculum.focus_concept = target.id if target else None
    if target is not None:
        curriculum.focus_area = target.area
    curriculum.probe_results = {}


def concept(curriculum: CurriculumRow, key: str) -> Concept:
    for row in curriculum.concepts:
        if row.key == key:
            return concept_from_row(row)
    raise NotFound(ErrorCode.CONCEPT_NOT_FOUND)


def _audit_decision(
    summary: str,
    ctx: MapContext,
    state: PickerState,
    lesson_id: uuid.UUID | None = None,
    **details,
) -> None:
    """Record what the engine picked and everything it picked from."""
    audit.record(
        audit.Kind.DECISION,
        summary,
        lesson_id=lesson_id,
        data={
            **details,
            "branch_mode": ctx.curriculum.branch_mode,
            "focus": state.focus_concept,
            "focus_area": state.path.focus_area,
            "last_concept": state.path.last_concept,
            "probe_results": dict(state.probe_results),
            "lessons_since_verification": state.lessons_since_verification,
            "lessons_since_retrieval": state.lessons_since_retrieval,
            "load_zone": state.load_zone.value,
            "last_reason": state.last_reason.value if state.last_reason else None,
            "reviews_today": state.reviews_today,
            "standings": _standings(ctx.learner),
        },
    )


def _standings(learner: LearnerModel) -> dict[str, list[str]]:
    standings: dict[str, list[str]] = {}
    for key, state in learner.states().items():
        standings.setdefault(state.standing.value, []).append(key)
    return {k: sorted(v) for k, v in standings.items()}
