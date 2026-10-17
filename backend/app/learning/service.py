"""LearningService: the use cases behind the API.

Each method loads rows, rebuilds the engine's domain objects, lets the engine decide and the
tutor teach, then persists the result. Time comes from an injected clock and policies come
from the curriculum's settings, so the flow is testable end to end with a fake LLM.
"""

import uuid
from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from typing import Literal, get_args

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import audit
from app.audit.context import bind, set_ids
from app.engine import (
    BranchMode,
    Choice,
    Concept,
    ConceptGraph,
    GraphError,
    LearnerModel,
    LoadGauge,
    LoadReading,
    NextStep,
    PathContext,
    PickerState,
    Reason,
    Standing,
    StudyEvent,
    Zone,
    apply_probe,
    branch_policy,
    lessons_to_goal,
    load_gauge,
    peek_after,
    pick_next_concept,
    place,
    priorities,
    probe_strategy,
    recommended_lessons_to_goal,
    retrieval_policy,
    suggest,
    verification_cadence,
)
from app.engine import gaps as uncovered_prerequisites
from app.learning.mapping import (
    apply_state,
    concept_from_row,
    concept_row,
    concept_rows,
    graph_from_rows,
    learner_from_rows,
)
from app.llm import LLMError
from app.models import (
    AssessmentRow,
    ConceptStateRow,
    CurriculumRow,
    LessonRow,
    ParkedQuestionRow,
    StudyEventRow,
)
from app.tutor import Turn, Tutor
from app.tutor.resources import LessonResources, LinkSource

Clock = Callable[[], datetime]
SessionFactory = Callable[[], AbstractContextManager[Session]]
ConceptStatus = Literal["locked", "available", "learning", "passed", "skipped", "unproven"]

MAX_TOPIC_LENGTH = 200
MAX_TEXT_LENGTH = 4000
CHECK_ONLY = {Reason.REVIEW, Reason.VERIFY, Reason.PROBE, Reason.RETRIEVAL}
GAUGE_HISTORY = timedelta(days=30)  # enough sessions for the learner's own baseline
MAX_ASSESSMENT_QUESTIONS = 5  # a brief placement conversation (TECH_SPEC D22)
PROBE_FOLLOW_UPS = 1  # probes are quick: at most one follow-up question


class NotFound(LookupError):
    pass


class Conflict(RuntimeError):
    """The request doesn't fit the current state (e.g. replying to a finished check)."""


class InvalidInput(ValueError):
    pass


@dataclass(frozen=True)
class ConceptView:
    key: str
    title: str
    area: str
    summary: str
    why_it_matters: str
    prerequisites: list[str]
    status: ConceptStatus
    mastery: float
    review_due: bool
    importance: int
    goal_relevance: int
    priority: float  # 0-100, personal (TECH_SPEC D24)
    tags: tuple[str, ...] = ()  # only on branch options, e.g. "Most important next"


@dataclass(frozen=True)
class CurriculumView:
    curriculum: CurriculumRow
    concepts: list[ConceptView]
    current_concept: str | None
    lessons_to_goal: int | None = None  # nearest idea serving the learner's goal (#212)
    recommended_to_goal: int | None = None  # all the essentials for their goal (#212)


@dataclass(frozen=True)
class ChoiceView:
    options: list[ConceptView]
    suggested: str  # the option "Suggest a path" recommends
    reason: str


@dataclass(frozen=True)
class UpNext:
    """A preview of the step after the current lesson (a hint; nothing is decided yet)."""

    kind: Literal["lesson", "choice", "done"]
    concept_key: str | None = None
    reason: str | None = None  # Reason value, e.g. "new" or "verify"
    options: tuple[str, ...] = ()  # at a choice


@dataclass(frozen=True)
class SessionView:
    """An open (or just finished) session, with the tutor's confidence in the learner."""

    lesson: LessonRow
    confidence: float  # 0..1; reaching 1.0 enables "advance" in a lesson
    can_advance: bool
    up_next: UpNext | None = None  # lessons only: where leaving it would go (#203)


@dataclass(frozen=True)
class ReplyResult:
    session: SessionView
    round_done: bool  # a check round just finished (vs. a follow-up, or an "ask" reply)
    passed: bool
    status: ConceptStatus
    can_move_on: bool  # not passed and still blocking: offer "move on anyway"


@dataclass(frozen=True)
class QuestionResult:
    concept_key: str
    concept_title: str
    short_answer: str
    parked: bool  # False when the concept is already passed: nothing to wait for


NextResult = SessionView | ChoiceView | None


class LearningService:
    def __init__(
        self,
        session: Session,
        tutor: Tutor,
        clock: Clock = lambda: datetime.now(UTC),
        verify_every_n_lessons: int = 3,
        max_follow_ups: int = 2,
        max_probes: int = 4,
        retrieve_every_n_lessons: int = 4,
        gauge: LoadGauge | None = None,
    ):
        self._session = session
        self._tutor = tutor
        self._clock = clock
        self._cadence = verification_cadence(verify_every_n_lessons)
        self._max_follow_ups = max_follow_ups
        self._probes = probe_strategy(max_probes)
        self._retrieval = retrieval_policy(retrieve_every_n_lessons)
        self._gauge = gauge or load_gauge()

    # --- curricula ---

    def start_curriculum(self, topic: str) -> CurriculumRow:
        """Create the curriculum row; the map itself is generated by `CurriculumGenerator`."""
        curriculum = CurriculumRow(
            topic=_clean(topic, "Topic", MAX_TOPIC_LENGTH), created_at=self._clock()
        )
        self._session.add(curriculum)
        self._session.commit()
        return curriculum

    def list_curricula(self) -> list[CurriculumRow]:
        query = select(CurriculumRow).order_by(CurriculumRow.created_at.desc())
        return list(self._session.scalars(query))

    def get_curriculum(self, curriculum_id: uuid.UUID) -> CurriculumView:
        curriculum = self._curriculum(curriculum_id)
        if curriculum.status in ("generating", "failed"):
            return _raw_view(curriculum)
        pending = self._pending_lesson(curriculum_id)
        graph, learner = graph_from_rows(curriculum), self._learner(curriculum_id)
        return CurriculumView(
            curriculum,
            self._concept_views(graph, learner),
            pending.concept_key if pending else None,
            lessons_to_goal(graph, learner),
            recommended_lessons_to_goal(graph, learner, priorities(graph, learner)),
        )

    def approve(self, curriculum_id: uuid.UUID, branch_mode: str) -> CurriculumView:
        curriculum = self._curriculum(curriculum_id)
        if curriculum.status != "draft":
            raise Conflict("Only a finished, unapproved map can be approved")
        curriculum.branch_mode = _branch_mode(branch_mode)
        curriculum.status = "active"
        self._session.commit()
        return self.get_curriculum(curriculum_id)

    def update_settings(
        self,
        curriculum_id: uuid.UUID,
        branch_mode: str | None = None,
        resource_links: str | None = None,
    ) -> CurriculumView:
        curriculum = self._curriculum(curriculum_id)
        if branch_mode is not None:
            curriculum.branch_mode = _branch_mode(branch_mode)
        if resource_links is not None:
            if resource_links not in get_args(LinkSource):
                raise InvalidInput(f"Unknown resource link source {resource_links!r}")
            curriculum.resource_links = resource_links
        self._session.commit()
        return self.get_curriculum(curriculum_id)

    def delete(self, curriculum_id: uuid.UUID) -> None:
        self._session.delete(self._curriculum(curriculum_id))
        self._session.commit()

    # --- what's next ---

    def next(self, curriculum_id: uuid.UUID) -> NextResult:
        """The unfinished session if there is one; otherwise whatever the engine picks.

        Returns a `ChoiceView` when the learner should pick a direction, or None when
        everything is passed and nothing is due.
        """
        curriculum = self._active_curriculum(curriculum_id)
        learner = self._learner(curriculum_id)
        pending = self._pending_lesson(curriculum_id)
        if pending is not None:
            return self._session_view(pending, learner)

        graph = graph_from_rows(curriculum)
        state = self._picker_state(curriculum)
        step = pick_next_concept(
            graph,
            learner,
            self._clock(),
            state,
            branch_policy(curriculum.branch_mode),
            self._cadence,
            self._probes,
            self._retrieval,
        )
        if step is None:
            _audit_decision("Nothing left to teach", curriculum, state, learner)
            return None
        if isinstance(step, Choice):
            _audit_decision(
                f"Asked the learner to choose: {', '.join(step.options)}",
                curriculum,
                state,
                learner,
                options=list(step.options),
            )
            views = {v.key: v for v in self._concept_views(graph, learner)}
            suggestion = suggest(graph, learner, step.options, priorities(graph, learner))
            return ChoiceView(
                [replace(views[key], tags=suggestion.tags[key]) for key in step.options],
                suggested=suggestion.concept_id,
                reason=suggestion.reason,
            )
        lesson = self._open_session(
            curriculum, graph, learner, step, _why(step, curriculum, graph, state.load_zone)
        )
        _audit_decision(
            f"Next: {step.concept_id} ({step.reason.value})",
            curriculum,
            state,
            learner,
            lesson_id=lesson.id,
            concept=step.concept_id,
            reason=step.reason.value,
            gaps=lesson.gaps,
            why=lesson.why,
        )
        return self._session_view(lesson, learner)

    def choose(self, curriculum_id: uuid.UUID, concept_key: str) -> NextResult:
        """The learner picked a direction at a fork."""
        curriculum = self._active_curriculum(curriculum_id)
        _set_focus(curriculum, _concept(curriculum, concept_key))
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
        curriculum = self._active_curriculum(curriculum_id)
        concept = _concept(curriculum, concept_key)
        self._abandon_pending(curriculum_id)
        _set_focus(curriculum, concept)
        learner = self._learner(curriculum_id)
        audit.record(
            audit.Kind.ACTION,
            f"Clicked {concept.id} ({learner.standing(concept.id).value})",
            data={"concept": concept.id, "standing": learner.standing(concept.id).value},
        )
        if learner.standing(concept.id) is Standing.PASSED:
            step = NextStep(concept.id, Reason.REVIEW)
            graph = graph_from_rows(curriculum)
            lesson = self._open_session(
                curriculum, graph, learner, step, "You chose to practice this."
            )
            return self._session_view(lesson, learner)
        self._session.commit()
        return self.next(curriculum_id)

    def move_on(self, curriculum_id: uuid.UUID, concept_key: str) -> CurriculumView:
        """Advance past a concept that wasn't passed (shown as "keep practicing")."""
        curriculum = self._active_curriculum(curriculum_id)
        _concept(curriculum, concept_key)
        learner = self._learner(curriculum_id)
        before = learner.standing(concept_key)
        learner.move_on(concept_key)
        self._save_states(curriculum_id, learner)
        pending = self._pending_lesson(curriculum_id)
        if pending is not None and pending.concept_key == concept_key:
            pending.finished_at = self._clock()
        audit.record(
            audit.Kind.ACTION,
            f"Moved on from {concept_key}",
            data={"concept": concept_key, "before": before, "after": learner.standing(concept_key)},
        )
        if curriculum.focus_concept == concept_key:
            _set_focus(curriculum, None)
        self._session.commit()
        return self.get_curriculum(curriculum_id)

    # --- the learning gauge (TECH_SPEC D26) ---

    def load_reading(self) -> LoadReading:
        """How close the learner is to diminishing returns, across all their maps."""
        now = self._clock()
        rows = self._session.scalars(
            select(StudyEventRow).where(StudyEventRow.occurred_at > now - GAUGE_HISTORY)
        )
        events = [
            StudyEvent(r.occurred_at, r.kind, r.mastered_before, r.score, r.latency_ms)
            for r in rows
        ]
        return self._gauge.read(events, now)

    # --- the lesson conversation ---

    def reply(
        self,
        lesson_id: uuid.UUID,
        message: str,
        mode: str = "answer",
        latency_ms: int | None = None,
    ) -> ReplyResult:
        """The learner's message in a session: an answer to the check, or their own question.

        Lessons (new/continue) are ongoing: each answered round updates the tutor's confidence
        and, while the session is open, a fresh question follows. The learner leaves with
        `advance` once confident (or `move_on`). Quick checks (probe, review, verify) are a
        single round that finishes the session (TECH_SPEC D21).
        """
        lesson = self._session.get(LessonRow, lesson_id)
        if lesson is None:
            raise NotFound("Lesson not found")
        if lesson.finished_at is not None:
            raise Conflict("This session is already finished")
        if mode not in ("answer", "ask"):
            raise InvalidInput(f"Unknown mode {mode!r}")
        set_ids(lesson_id=lesson.id)
        curriculum = self._curriculum(lesson.curriculum_id)
        graph = graph_from_rows(curriculum)
        learner = self._learner(curriculum.id)
        event = StudyEventRow(
            curriculum_id=curriculum.id,
            lesson_id=lesson.id,
            concept_key=lesson.concept_key,
            kind=mode,
            reason=lesson.reason,
            mastered_before=learner.standing(lesson.concept_key) is Standing.PASSED,
            latency_ms=latency_ms if mode == "answer" else None,
        )
        reading = self.load_reading()  # before this message, for the validation report
        event.load, event.zone = reading.load, reading.zone.value
        if mode == "ask":
            question = _clean(message, "Question", MAX_TEXT_LENGTH)
            self._discuss(curriculum, graph, learner, lesson, question)
            result = self._reply_result(lesson, learner, graph, round_done=False)
        else:
            answer = _clean(message, "Answer", MAX_TEXT_LENGTH, allow_empty=True)
            result = self._answer(curriculum, graph, learner, lesson, answer)
        event.occurred_at = self._clock()
        event.score = lesson.score if result.round_done else None
        self._session.add(event)
        self._session.commit()
        return result

    def advance(self, lesson_id: uuid.UUID) -> NextResult:
        """Leave a lesson the tutor is confident about, and go on to what's next."""
        lesson = self._session.get(LessonRow, lesson_id)
        if lesson is None:
            raise NotFound("Lesson not found")
        learner = self._learner(lesson.curriculum_id)
        if learner.standing(lesson.concept_key) is not Standing.PASSED:
            raise Conflict("Keep going until the tutor is confident, or move on anyway")
        if lesson.finished_at is None:
            lesson.finished_at = self._clock()
            lesson.passed = True
            self._session.commit()
        audit.record(audit.Kind.ACTION, f"Advanced past {lesson.concept_key}", lesson_id=lesson.id)
        return self.next(lesson.curriculum_id)

    def _answer(
        self,
        curriculum: CurriculumRow,
        graph: ConceptGraph,
        learner: LearnerModel,
        lesson: LessonRow,
        answer: str,
    ) -> ReplyResult:
        key = lesson.concept_key
        round_messages = [
            m for m in lesson.messages[lesson.round_start :] if m.get("mode", "answer") == "answer"
        ]
        transcript = [Turn(m["role"], m["text"]) for m in round_messages]
        transcript.append(Turn("learner", answer))
        limit = PROBE_FOLLOW_UPS if lesson.reason == Reason.PROBE.value else self._max_follow_ups
        turn = self._tutor.continue_check(graph, key, transcript, lesson.follow_ups >= limit)
        lesson.messages = [*lesson.messages, _msg("learner", answer), _msg("tutor", turn.reply)]

        if not turn.done:
            lesson.follow_ups += 1
            self._session.commit()
            audit.record(
                audit.Kind.RESULT,
                f"Follow-up asked on {key} (score so far {turn.score:.2f})",
                data={
                    "concept": key,
                    "reason": lesson.reason,
                    "done": False,
                    "score": turn.score,
                    "follow_ups": lesson.follow_ups,
                },
                sensitive={"answer": answer, "follow_up": turn.reply},
            )
            return self._reply_result(lesson, learner, graph, round_done=False)

        before = {k: s.standing.value for k, s in learner.states().items()}
        practice = Reason(lesson.reason) not in CHECK_ONLY and learner.standing(key) is (
            Standing.PASSED
        )
        if not practice:  # once confident, more rounds are practice and don't count against
            self._apply_result(curriculum, graph, learner, lesson, turn.score)
        lesson.score = turn.score
        lesson.misconceptions = turn.misconceptions
        lesson.passed = learner.standing(key) is Standing.PASSED
        if Reason(lesson.reason) in CHECK_ONLY:
            lesson.finished_at = self._clock()
        else:
            self._next_round(graph, learner, lesson)
        self._session.commit()

        changed = {
            k: f"{before.get(k, 'new')} → {s.standing.value}"
            for k, s in learner.states().items()
            if before.get(k, "new") != s.standing.value
        }
        audit.record(
            audit.Kind.RESULT,
            f"{lesson.reason} round on {key}: score {turn.score:.2f} → "
            f"{learner.standing(key).value}{' (practice)' if practice else ''}",
            data={
                "concept": key,
                "reason": lesson.reason,
                "done": True,
                "score": turn.score,
                "practice": practice,
                "confidence": self._confidence(learner, key),
                "standing_changes": changed,
                "focus_after": curriculum.focus_concept,
            },
            sensitive={
                "round": [*round_messages, _msg("learner", answer)],
                "feedback": turn.reply,
                "misconceptions": turn.misconceptions,
            },
        )
        return self._reply_result(lesson, learner, graph, round_done=True)

    def _next_round(self, graph: ConceptGraph, learner: LearnerModel, lesson: LessonRow) -> None:
        """Keep the lesson going with a fresh question from a new angle."""
        question = self._tutor.write_check_question(graph, lesson.concept_key, learner.cleared())
        lesson.messages = [*lesson.messages, _msg("tutor", question)]
        lesson.round_start = len(lesson.messages) - 1
        lesson.follow_ups = 0

    def _discuss(
        self,
        curriculum: CurriculumRow,
        graph: ConceptGraph,
        learner: LearnerModel,
        lesson: LessonRow,
        question: str,
    ) -> None:
        key = lesson.concept_key
        # The whole lesson conversation: the learner's check answers show what they already
        # understand, which the answer should build on (dev note #94).
        history = [Turn(m["role"], m["text"], m.get("mode", "answer")) for m in lesson.messages]
        reply = self._tutor.discuss(
            graph, key, question, learner.cleared(), lesson.explanation, history
        )
        lesson.messages = [
            *lesson.messages,
            _msg("learner", question, "ask"),
            _msg("tutor", reply.answer, "ask"),
        ]
        about = reply.about_concept_id
        parked = about != key and learner.standing(about) is not Standing.PASSED
        if parked:  # it'll come up properly in that concept's lesson
            self._session.add(
                ParkedQuestionRow(
                    curriculum_id=curriculum.id,
                    concept_key=about,
                    question=question,
                    short_answer=reply.answer,
                    asked_at=self._clock(),
                )
            )
        self._session.commit()
        audit.record(
            audit.Kind.ACTION,
            f"Asked a question during {key} (about {about})",
            data={"concept": key, "about": about, "parked": parked},
            sensitive={"question": question, "answer": reply.answer},
        )

    def _reply_result(
        self, lesson: LessonRow, learner: LearnerModel, graph: ConceptGraph, round_done: bool
    ) -> ReplyResult:
        key = lesson.concept_key
        standing = learner.standing(key)
        return ReplyResult(
            session=self._session_view(lesson, learner),
            round_done=round_done,
            passed=standing is Standing.PASSED,
            status=_status(graph, learner, key),
            can_move_on=Reason(lesson.reason) not in CHECK_ONLY
            and standing in (Standing.NEW, Standing.LEARNING),
        )

    def _session_view(self, lesson: LessonRow, learner: LearnerModel) -> SessionView:
        key = lesson.concept_key
        teaching = Reason(lesson.reason) not in CHECK_ONLY
        return SessionView(
            lesson=lesson,
            confidence=self._confidence(learner, key),
            can_advance=teaching and learner.standing(key) is Standing.PASSED,
            up_next=self._up_next(lesson, learner) if teaching else None,
        )

    def _up_next(self, lesson: LessonRow, learner: LearnerModel) -> UpNext:
        """Where "Next lesson" (or "Move on anyway") would lead from here."""
        curriculum = self._curriculum(lesson.curriculum_id)
        graph = graph_from_rows(curriculum)
        step = peek_after(
            graph,
            learner,
            self._clock(),
            lesson.concept_key,
            self._picker_state(curriculum),
            branch_policy(curriculum.branch_mode),
            self._cadence,
            self._probes,
            self._retrieval,
        )
        if step is None:
            return UpNext("done")
        if isinstance(step, Choice):
            return UpNext("choice", options=tuple(step.options))
        return UpNext("lesson", step.concept_id, step.reason.value)

    @staticmethod
    def _confidence(learner: LearnerModel, key: str) -> float:
        """How sure the tutor is that the learner has this concept: 1.0 once it's passed."""
        if learner.standing(key) is Standing.PASSED:
            return 1.0
        return min(1.0, learner.state(key).mastery / learner.policy.mastery_threshold)

    def lesson_resources(self, lesson_id: uuid.UUID) -> LessonResources:
        """Practice ideas and links for a lesson, generated once per link source and cached."""
        lesson = self._session.get(LessonRow, lesson_id)
        if lesson is None:
            raise NotFound("Lesson not found")
        curriculum = self._curriculum(lesson.curriculum_id)
        cached = LessonResources.model_validate(lesson.resources) if lesson.resources else None
        if cached is not None and cached.source == curriculum.resource_links:
            return cached
        set_ids(lesson_id=lesson.id)
        resources = self._tutor.suggest_resources(
            graph_from_rows(curriculum),
            lesson.concept_key,
            self._learner(curriculum.id).cleared(),
            curriculum.resource_links,
        )
        lesson.resources = resources.model_dump()
        self._session.commit()
        return resources

    # --- tangent questions ---

    def ask_question(self, curriculum_id: uuid.UUID, question: str) -> QuestionResult:
        """Answer briefly now; park the question with the concept that will answer it fully."""
        curriculum = self._active_curriculum(curriculum_id)
        question = _clean(question, "Question", MAX_TEXT_LENGTH)
        graph = graph_from_rows(curriculum)
        routing = self._tutor.route_question(graph, question)

        learner = self._learner(curriculum_id)
        already_learned = learner.standing(routing.concept_id) is Standing.PASSED
        audit.record(
            audit.Kind.ACTION,
            f"Tangent question routed to {routing.concept_id}",
            data={"concept": routing.concept_id, "parked": not already_learned},
            sensitive={"question": question, "short_answer": routing.short_answer},
        )
        if not already_learned:
            self._session.add(
                ParkedQuestionRow(
                    curriculum_id=curriculum_id,
                    concept_key=routing.concept_id,
                    question=question,
                    short_answer=routing.short_answer,
                    asked_at=self._clock(),
                )
            )
            self._session.commit()
        return QuestionResult(
            concept_key=routing.concept_id,
            concept_title=graph[routing.concept_id].title,
            short_answer=routing.short_answer,
            parked=not already_learned,
        )

    # --- placement assessment ---

    def start_assessment(self, curriculum_id: uuid.UUID) -> AssessmentRow:
        """Start (or resume) a brief conversation that places the learner on the map."""
        curriculum = self._active_curriculum(curriculum_id)
        existing = self._open_assessment(curriculum_id)
        if existing is not None:
            return existing
        graph = graph_from_rows(curriculum)
        turn = self._tutor.assess(graph, curriculum.topic, [], MAX_ASSESSMENT_QUESTIONS)
        row = AssessmentRow(
            curriculum_id=curriculum_id,
            messages=[_msg("tutor", turn.reply)],
            started_at=self._clock(),
            placed=[],
        )
        self._session.add(row)
        try:
            self._session.commit()
        except IntegrityError:  # a concurrent request started one first
            self._session.rollback()
            return self._open_assessment(curriculum_id) or row
        audit.record(audit.Kind.ACTION, "Started a placement assessment")
        return row

    def reply_assessment(self, assessment_id: uuid.UUID, message: str) -> AssessmentRow:
        row = self._assessment(assessment_id)
        message = _clean(message, "Answer", MAX_TEXT_LENGTH)
        row.messages = [*row.messages, _msg("learner", message)]
        return self._assess(row, MAX_ASSESSMENT_QUESTIONS - _questions_asked(row))

    def finish_assessment(self, assessment_id: uuid.UUID) -> AssessmentRow:
        """Place the learner now, with whatever the conversation has shown so far."""
        return self._assess(self._assessment(assessment_id), turns_left=0)

    def _assess(self, row: AssessmentRow, turns_left: int) -> AssessmentRow:
        curriculum = self._curriculum(row.curriculum_id)
        graph = graph_from_rows(curriculum)
        transcript = [Turn(m["role"], m["text"]) for m in row.messages]
        turn = self._tutor.assess(graph, curriculum.topic, transcript, turns_left)
        row.messages = [*row.messages, _msg("tutor", turn.reply)]
        if turn.done:
            learner = self._learner(curriculum.id)
            row.placed = place(graph, learner, turn.known_concept_ids)
            for nudge in turn.nudges:
                learner.adjust_priority(nudge.concept_id, nudge.factor)
            row.level = turn.level
            row.summary = turn.reply
            row.finished_at = self._clock()
            self._save_states(curriculum.id, learner)
            _set_focus(curriculum, None)
            self._abandon_pending(curriculum.id)  # the path changed; start fresh from here
            audit.record(
                audit.Kind.RESULT,
                f"Assessment placed the learner: {turn.level} ({len(row.placed)} skipped)",
                data={
                    "level": turn.level,
                    "judged_known": turn.known_concept_ids,
                    "skipped": row.placed,
                    "nudges": [n.model_dump() for n in turn.nudges],
                },
                sensitive={"conversation": row.messages},
            )
        self._session.commit()
        return row

    def _assessment(self, assessment_id: uuid.UUID) -> AssessmentRow:
        row = self._session.get(AssessmentRow, assessment_id)
        if row is None:
            raise NotFound("Assessment not found")
        if row.finished_at is not None:
            raise Conflict("This assessment is already finished")
        set_ids(curriculum_id=row.curriculum_id)
        return row

    def _open_assessment(self, curriculum_id: uuid.UUID) -> AssessmentRow | None:
        return self._session.scalar(
            select(AssessmentRow).where(
                AssessmentRow.curriculum_id == curriculum_id,
                AssessmentRow.finished_at.is_(None),
            )
        )

    # --- debugging ---

    def snapshot(self, curriculum_id: uuid.UUID) -> dict:
        """The learner's situation right now, saved with a dev note (TECH_SPEC D20)."""
        curriculum = self._curriculum(curriculum_id)
        snapshot: dict = {
            "topic": curriculum.topic,
            "status": curriculum.status,
            "branch_mode": curriculum.branch_mode,
            "focus": curriculum.focus_concept,
            "focus_area": curriculum.focus_area,
            "probe_results": curriculum.probe_results,
        }
        pending = self._pending_lesson(curriculum_id)
        if pending is not None:
            snapshot["open_session"] = {
                "lesson_id": str(pending.id),
                "concept": pending.concept_key,
                "reason": pending.reason,
                "gaps": pending.gaps,
                "follow_ups": pending.follow_ups,
                "messages": pending.messages,
            }
        if curriculum.status in ("draft", "active"):
            views = self._concept_views(graph_from_rows(curriculum), self._learner(curriculum_id))
            snapshot["concepts"] = {v.key: v.status for v in views}
        return snapshot

    # --- helpers ---

    def _open_session(
        self,
        curriculum: CurriculumRow,
        graph: ConceptGraph,
        learner: LearnerModel,
        step: NextStep,
        why: str,
    ) -> LessonRow:
        now = self._clock()
        key = step.concept_id
        lesson = LessonRow(
            curriculum_id=curriculum.id,
            concept_key=key,
            reason=step.reason.value,
            new_terms=[],
            created_at=now,
            follow_ups=0,
            round_start=0,
            why=why,
        )
        if step.reason in CHECK_ONLY:
            question = self._tutor.write_check_question(graph, key, learner.cleared())
        else:
            parked = self._parked_questions(curriculum.id, key)
            missing = uncovered_prerequisites(graph, learner, key)
            content = self._tutor.write_lesson(
                graph, key, learner.cleared(), [p.question for p in parked], missing
            )
            lesson.gaps = missing
            for p in parked:
                p.released_at = now
            lesson.explanation = content.explanation
            lesson.example = content.example
            lesson.new_terms = content.new_terms
            question = content.check_question
        lesson.messages = [_msg("tutor", question)]
        self._session.add(lesson)
        try:
            self._session.commit()
        except IntegrityError:
            # A concurrent request opened a session first (one_open_lesson_per_curriculum).
            self._session.rollback()
            existing = self._pending_lesson(curriculum.id)
            if existing is None:
                raise
            return existing
        return lesson

    def _apply_result(
        self,
        curriculum: CurriculumRow,
        graph: ConceptGraph,
        learner: LearnerModel,
        lesson: LessonRow,
        score: float,
    ) -> None:
        now = self._clock()
        key = lesson.concept_key
        reason = Reason(lesson.reason)
        if reason is Reason.PROBE:
            known = apply_probe(graph, learner, key, score, now)
            curriculum.probe_results = {**curriculum.probe_results, key: known}
        elif reason is Reason.RETRIEVAL:
            learner.record_retrieval(key, score, now)
        elif reason in CHECK_ONLY:
            learner.record_check(key, score, now)
        else:
            learner.record_lesson_answer(key, score, now)
        self._save_states(curriculum.id, learner)
        if curriculum.focus_concept == key and learner.standing(key) is Standing.PASSED:
            _set_focus(curriculum, None)

    def _picker_state(self, curriculum: CurriculumRow) -> PickerState:
        finished = select(LessonRow).where(
            LessonRow.curriculum_id == curriculum.id, LessonRow.finished_at.is_not(None)
        )
        last = self._session.scalar(finished.order_by(LessonRow.finished_at.desc()).limit(1))

        def finished_since_last(reason: Reason) -> int:
            last_of_kind = self._session.scalar(
                select(func.max(LessonRow.finished_at)).where(
                    LessonRow.curriculum_id == curriculum.id, LessonRow.reason == reason.value
                )
            )
            since = finished
            if last_of_kind is not None:
                since = since.where(LessonRow.finished_at > last_of_kind)
            return self._session.scalar(select(func.count()).select_from(since.subquery())) or 0

        return PickerState(
            focus_concept=curriculum.focus_concept,
            probe_results=curriculum.probe_results,
            path=PathContext(
                focus_area=curriculum.focus_area,
                last_concept=last.concept_key if last else None,
            ),
            lessons_since_verification=finished_since_last(Reason.VERIFY),
            lessons_since_retrieval=finished_since_last(Reason.RETRIEVAL),
            load_zone=self.load_reading().zone,
        )

    def _concept_views(self, graph: ConceptGraph, learner: LearnerModel) -> list[ConceptView]:
        now = self._clock()
        scores = priorities(graph, learner)
        return [
            ConceptView(
                key=c.id,
                title=c.title,
                area=c.area,
                summary=c.summary,
                why_it_matters=c.why_it_matters,
                prerequisites=sorted(c.prerequisites),
                status=_status(graph, learner, c.id),
                mastery=learner.state(c.id).mastery,
                review_due=learner.standing(c.id) is Standing.PASSED
                and learner.is_due_for_review(c.id, now),
                importance=c.importance,
                goal_relevance=c.goal_relevance,
                priority=scores[c.id],
            )
            for c in graph
        ]

    def _curriculum(self, curriculum_id: uuid.UUID) -> CurriculumRow:
        curriculum = self._session.get(CurriculumRow, curriculum_id)
        if curriculum is None:
            raise NotFound("Curriculum not found")
        set_ids(curriculum_id=curriculum.id)
        return curriculum

    def _active_curriculum(self, curriculum_id: uuid.UUID) -> CurriculumRow:
        curriculum = self._curriculum(curriculum_id)
        if curriculum.status != "active":
            raise Conflict("Approve the concept map before starting lessons")
        return curriculum

    def _learner(self, curriculum_id: uuid.UUID) -> LearnerModel:
        rows = self._session.scalars(
            select(ConceptStateRow).where(ConceptStateRow.curriculum_id == curriculum_id)
        )
        return learner_from_rows(list(rows))

    def _save_states(self, curriculum_id: uuid.UUID, learner: LearnerModel) -> None:
        for key, state in learner.states().items():
            row = self._session.get(ConceptStateRow, (curriculum_id, key))
            if row is None:
                row = ConceptStateRow(curriculum_id=curriculum_id, concept_key=key)
                self._session.add(row)
            apply_state(row, state)

    def _pending_lesson(self, curriculum_id: uuid.UUID) -> LessonRow | None:
        return self._session.scalar(
            select(LessonRow)
            .where(LessonRow.curriculum_id == curriculum_id, LessonRow.finished_at.is_(None))
            .order_by(LessonRow.created_at.desc())
            .limit(1)
        )

    def _abandon_pending(self, curriculum_id: uuid.UUID) -> None:
        """Close unfinished sessions when the learner changes direction."""
        open_lessons = self._session.scalars(
            select(LessonRow).where(
                LessonRow.curriculum_id == curriculum_id, LessonRow.finished_at.is_(None)
            )
        )
        for pending in list(open_lessons):
            if any(m["role"] == "learner" for m in pending.messages):
                # Keep a conversation the learner took part in; just close it.
                pending.finished_at = self._clock()
                continue
            # Untouched: drop it, and its released questions go back to waiting.
            self._session.execute(
                update(ParkedQuestionRow)
                .where(
                    ParkedQuestionRow.curriculum_id == curriculum_id,
                    ParkedQuestionRow.concept_key == pending.concept_key,
                    ParkedQuestionRow.released_at == pending.created_at,
                )
                .values(released_at=None)
            )
            self._session.delete(pending)
        self._session.flush()

    def _parked_questions(self, curriculum_id: uuid.UUID, key: str) -> list[ParkedQuestionRow]:
        query = select(ParkedQuestionRow).where(
            ParkedQuestionRow.curriculum_id == curriculum_id,
            ParkedQuestionRow.concept_key == key,
            ParkedQuestionRow.released_at.is_(None),
        )
        return list(self._session.scalars(query.order_by(ParkedQuestionRow.asked_at)))


class CurriculumGenerator:
    """Builds a curriculum's map in the background, saving concepts as they stream in so
    the UI can show the map growing. Uses its own DB session: it outlives the request."""

    def __init__(self, session_factory: SessionFactory, tutor: Tutor) -> None:
        self._session_factory = session_factory
        self._tutor = tutor

    def run(self, curriculum_id: uuid.UUID) -> None:
        with bind(curriculum_id=curriculum_id), self._session_factory() as session:
            curriculum = session.get(CurriculumRow, curriculum_id)
            if curriculum is None:
                return
            streamed: set[str] = set()

            def on_concept(concept: Concept) -> None:
                if concept.id in streamed:
                    return
                streamed.add(concept.id)
                curriculum.concepts.append(concept_row(concept, len(streamed)))
                session.commit()

            def on_restart(error: str) -> None:
                audit.record(
                    audit.Kind.GENERATION,
                    f"Map invalid after {len(streamed)} concepts; regenerating",
                    data={"error": error, "concepts_discarded": sorted(streamed)},
                )
                streamed.clear()
                curriculum.concepts.clear()
                session.commit()

            audit.record(
                audit.Kind.GENERATION, "Map generation started", data={"topic": curriculum.topic}
            )
            try:
                graph = self._tutor.generate_concept_graph(curriculum.topic, on_concept, on_restart)
            except (LLMError, GraphError) as exc:
                curriculum.status = "failed"
                curriculum.error = str(exc)
                session.commit()
                audit.record(
                    audit.Kind.GENERATION, "Map generation failed", data={"error": str(exc)}
                )
                return
            # Replace streamed rows with the validated graph (final teaching order).
            curriculum.concepts.clear()
            session.flush()
            curriculum.concepts = concept_rows(graph)
            curriculum.status = "draft"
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


def _audit_decision(
    summary: str,
    curriculum: CurriculumRow,
    state: PickerState,
    learner: LearnerModel,
    lesson_id: uuid.UUID | None = None,
    **details,
) -> None:
    """Record what the engine picked and everything it picked from."""
    standings: dict[str, list[str]] = {}
    for key, concept_state in learner.states().items():
        standings.setdefault(concept_state.standing.value, []).append(key)
    audit.record(
        audit.Kind.DECISION,
        summary,
        lesson_id=lesson_id,
        data={
            **details,
            "branch_mode": curriculum.branch_mode,
            "focus": state.focus_concept,
            "focus_area": state.path.focus_area,
            "last_concept": state.path.last_concept,
            "probe_results": dict(state.probe_results),
            "lessons_since_verification": state.lessons_since_verification,
            "lessons_since_retrieval": state.lessons_since_retrieval,
            "load_zone": state.load_zone.value,
            "standings": {k: sorted(v) for k, v in standings.items()},
        },
    )


def _status(graph: ConceptGraph, learner: LearnerModel, key: str) -> ConceptStatus:
    standing = learner.standing(key)
    if standing is Standing.NEW:
        return "available" if graph.is_unlocked(key, learner.cleared()) else "locked"
    return standing.value  # type: ignore[return-value]


def _set_focus(curriculum: CurriculumRow, concept: Concept | None) -> None:
    """Point the learner at a concept (or clear the focus); probing starts afresh."""
    curriculum.focus_concept = concept.id if concept else None
    if concept is not None:
        curriculum.focus_area = concept.area
    curriculum.probe_results = {}


def _concept(curriculum: CurriculumRow, key: str) -> Concept:
    for row in curriculum.concepts:
        if row.key == key:
            return concept_from_row(row)
    raise NotFound(f"No concept {key!r} in this curriculum")


def _raw_view(curriculum: CurriculumRow) -> CurriculumView:
    """Concepts as they stand mid-generation: not necessarily a valid graph yet."""
    views = [
        ConceptView(
            key=row.key,
            title=row.title,
            area=row.area,
            summary=row.summary,
            why_it_matters=row.why_it_matters,
            prerequisites=list(row.prerequisites),
            status="locked" if row.prerequisites else "available",
            mastery=0.0,
            review_due=False,
            importance=row.importance or 3,
            goal_relevance=row.goal_relevance if row.goal_relevance is not None else 3,
            priority=0.0,
        )
        for row in curriculum.concepts
    ]
    return CurriculumView(curriculum, views, None)


def _branch_mode(mode: str) -> str:
    if mode not in get_args(BranchMode):
        raise InvalidInput(f"Unknown branch mode {mode!r}")
    return mode


def _questions_asked(row: AssessmentRow) -> int:
    return sum(m["role"] == "tutor" for m in row.messages)


def assessment_questions_left(row: AssessmentRow) -> int:
    return 0 if row.finished_at else max(0, MAX_ASSESSMENT_QUESTIONS - _questions_asked(row))


def _msg(role: str, text: str, mode: str = "answer") -> dict[str, str]:
    return {"role": role, "text": text, "mode": mode}


def _why(
    step: NextStep, curriculum: CurriculumRow, graph: ConceptGraph, zone: Zone = Zone.GREEN
) -> str:
    """Why this session, in the learner's words (shown above the lesson)."""
    concept = graph[step.concept_id]
    match step.reason:
        case Reason.NEW if curriculum.focus_concept == concept.id:
            return "You chose this."
        case Reason.NEW:
            return f"The next step in {concept.area}."
        case Reason.CONTINUE:
            return "Picking up where you left off."
        case Reason.REVIEW:
            return "It's been a while: a quick review so it sticks."
        case Reason.VERIFY:
            return "You skipped past this earlier: a quick check that it's solid."
        case Reason.PROBE:
            return "Checking what you already know, so the lesson starts at the right level."
        case Reason.RETRIEVAL if zone is not Zone.GREEN:
            return "A quick refresher on something you know, to reset your focus."
        case Reason.RETRIEVAL:
            return (
                "A quick refresher on something you learned earlier: recalling it helps it stick."
            )
    return ""


def _clean(text: str, field: str, max_length: int, allow_empty: bool = False) -> str:
    text = text.strip()
    if not text and not allow_empty:
        raise InvalidInput(f"{field} must not be empty")
    if len(text) > max_length:
        raise InvalidInput(f"{field} must be at most {max_length} characters")
    return text


class CurriculumScorer:
    """One-time scoring for maps made before importance/goal scores existed (TECH_SPEC D24).
    Runs in the background; a map is scored at most once at a time."""

    _running: set[uuid.UUID] = set()

    def __init__(self, session_factory: SessionFactory, tutor: Tutor) -> None:
        self._session_factory = session_factory
        self._tutor = tutor

    @staticmethod
    def needs_scoring(curriculum: CurriculumRow) -> bool:
        return curriculum.status in ("draft", "active") and any(
            row.importance is None for row in curriculum.concepts
        )

    def run(self, curriculum_id: uuid.UUID) -> None:
        if curriculum_id in self._running:
            return
        self._running.add(curriculum_id)
        try:
            with bind(curriculum_id=curriculum_id), self._session_factory() as session:
                curriculum = session.get(CurriculumRow, curriculum_id)
                if curriculum is None or not self.needs_scoring(curriculum):
                    return
                try:
                    scores = self._tutor.score_concepts(
                        graph_from_rows(curriculum), curriculum.topic
                    )
                except LLMError:
                    return  # unscored maps still work; try again next time
                for row in curriculum.concepts:
                    row.importance, row.goal_relevance = scores.get(row.key, (3, 3))
                session.commit()
                audit.record(
                    audit.Kind.GENERATION, f"Scored {len(scores)} concepts on an older map"
                )
        finally:
            self._running.discard(curriculum_id)
