"""The lesson conversation: answers and questions, advancing, and resources.

Each reply reads what it needs, closes the transaction, lets the tutor grade or answer, then
writes in a short transaction that locks the lesson and checks its version, so a double-click
or a retry can't lose a message (TECH_SPEC D31). The rules (follow-up limits, practice,
when a session ends) come from the engine's SessionPolicy (TECH_SPEC D31); what each of a
lesson's questions is about and when it's passed, from its CheckPolicy (D65).
"""

import copy
import uuid
from dataclasses import dataclass, replace

from sqlalchemy import select

from app import audit
from app.audit.context import set_ids
from app.domain import ChatMode, Complexity, Message
from app.engine import (
    ConceptGraph,
    GradedRound,
    LearnerModel,
    LessonCheck,
    LoadReading,
    Reason,
    Standing,
    is_quick_check,
)
from app.errors import ErrorCode
from app.learning.base import MapContext, UseCase
from app.learning.checks import lesson_check, questions_asked, record_question, record_round
from app.learning.curricula import MAX_TEXT_LENGTH, clean
from app.learning.errors import Conflict, InvalidInput
from app.learning.path import Path, set_focus
from app.learning.presenters import status
from app.learning.repository import messages
from app.learning.views import NextResult, ReplyResult
from app.llm.research import Source
from app.models import LessonRow, ParkedQuestionRow, StudyEventRow
from app.tutor import Turn, citations
from app.tutor.conversation import Taught
from app.tutor.resources import LessonResources

TAUGHT_DISCUSSION_TURNS = 8  # of the learner's questions and the replies: bounded cost


@dataclass(frozen=True)
class _Read:
    """What a reply needs from the database, captured before the model call."""

    ctx: MapContext
    lesson_id: uuid.UUID
    version: int
    key: str
    reason: Reason
    explanation: str | None
    messages: list[Message]
    round_start: int
    follow_ups: int
    mastered_before: bool
    finished: bool  # a finished lesson can still take questions ("ask"), when revisited
    question_open: bool  # a check question is waiting for an answer
    complexity: Complexity  # how lessons on this map are pitched (D28)
    reading: LoadReading  # the gauge before this message, for validation (D26)
    sources: list[Source]  # what the lesson cites so far (D33)
    check: LessonCheck  # its key points and graded rounds (D65)
    asked: list[str]  # every check question it has asked

    def point_text(self, point: int | None) -> str | None:
        return self.check.points[point] if point is not None else None

    @property
    def taught(self) -> Taught | None:
        """What the lesson has told the learner, so its questions and grading stay within it
        and agree with it (D53). Quick checks have no lesson."""
        if not self.explanation:
            return None
        asked = [Turn(m.role, m.text, m.mode) for m in self.messages if m.mode == "ask"]
        return Taught(self.explanation, tuple(asked[-TAUGHT_DISCUSSION_TURNS:]))


class Lessons(UseCase):
    def reply(
        self,
        lesson_id: uuid.UUID,
        message: str,
        mode: str = "answer",
        latency_ms: int | None = None,
    ) -> ReplyResult:
        """The learner's message in a session: an answer to the check, or their own question.

        Lessons (new/continue) are ongoing: each answered round updates the tutor's confidence
        and a fresh question follows. Quick checks are one round that finishes the session.
        """
        if mode not in ("answer", "ask"):
            raise InvalidInput(ErrorCode.UNKNOWN_OPTION, field="mode")
        read = self._read(lesson_id)
        if mode == "ask":
            return self._ask(read, clean(message, "Question", MAX_TEXT_LENGTH))
        if read.finished:
            raise Conflict(ErrorCode.SESSION_FINISHED)
        if not read.question_open:
            raise Conflict(ErrorCode.CHOOSE_WHAT_NEXT)
        answer = clean(message, "Answer", MAX_TEXT_LENGTH, allow_empty=True)
        return self._answer(read, answer, latency_ms)

    def more(self, lesson_id: uuid.UUID) -> ReplyResult:
        """ "More questions" on a passed lesson: a fresh question from a new angle."""
        read = self._read(lesson_id)
        if read.finished:
            raise Conflict(ErrorCode.SESSION_FINISHED)
        if read.question_open:
            return self._result(read.ctx, self._repo.lesson(lesson_id), round_done=False)
        graph, key, cleared = read.ctx.graph, read.key, read.ctx.learner.cleared()
        point = read.point_text(self._policies.checks.next_point(read.check))
        self._end_read()
        question = self._tutor.write_check_question(
            graph, key, cleared, read.complexity, read.taught, point, read.asked
        )
        lesson = self._lock(read)
        self._open_round(lesson, question)
        self._session.commit()
        audit.record(audit.Kind.ACTION, f"Asked for more questions on {key}", lesson_id=lesson.id)
        return self._result(read.ctx, lesson, round_done=False)

    def rewrite(self, lesson_id: uuid.UUID) -> ReplyResult:
        """Rewrite an open lesson at the map's level now, after the learner changed it (D54).

        The text is rewritten from the lesson's own sources, so the numbers earlier replies
        cite still match. A question waiting at the start of a round is asked again at the
        new level, after a marker in the chat; answers, follow-ups and progress stay as
        they are."""
        read = self._read(lesson_id)
        row = self._repo.lesson(lesson_id)
        if read.finished or not read.explanation:
            raise Conflict(ErrorCode.NOTHING_TO_REWRITE)
        if row.level == read.complexity.value:
            return self._result(read.ctx, row, round_done=False)
        graph, key, cleared, gaps = read.ctx.graph, read.key, read.ctx.learner.cleared(), row.gaps
        # A follow-up is part of a round already answered: it stays.
        ask_again = read.question_open and read.follow_ups == 0
        self._end_read()

        content = self._tutor.write_lesson(
            graph, key, cleared, (), gaps, read.complexity, sources=read.sources
        )
        (explanation, example), _ = citations.cite(
            [content.explanation, content.example], read.sources, []
        )
        question = None
        if ask_again:
            asked = [Turn(m.role, m.text, m.mode) for m in read.messages if m.mode == "ask"]
            taught = Taught(explanation, tuple(asked[-TAUGHT_DISCUSSION_TURNS:]))
            # The key points stay: they're what the rounds so far were graded on.
            point = read.point_text(self._policies.checks.next_point(read.check))
            question = (
                content.check_question
                if read.round_start == 0
                else self._tutor.write_check_question(
                    graph, key, cleared, read.complexity, taught, point, read.asked
                )
            )

        lesson = self._lock(read)
        lesson.explanation, lesson.example = explanation, example
        lesson.new_terms = list(content.new_terms)
        lesson.level = read.complexity.value
        lesson.rewritten_at = len(lesson.messages)
        if question is not None:
            self._open_round(lesson, question)
        self._session.commit()
        audit.record(
            audit.Kind.ACTION,
            f"Rewrote the lesson on {key} at {read.complexity.value}",
            data={"concept": key, "level": read.complexity.value, "question": ask_again},
            lesson_id=lesson.id,
        )
        return self._result(read.ctx, lesson, round_done=False)

    def review(self, lesson_id: uuid.UUID) -> ReplyResult:
        """During a quick check, the lesson on its idea to look back at (D68): the latest one
        the learner had, or, for an idea placement skipped, one written now. It becomes the
        check's own lesson text, shown above the conversation, so the question and the
        grading agree with it too (D53). Asked again, it's already there."""
        read = self._read(lesson_id)
        if not is_quick_check(read.reason):
            raise Conflict(ErrorCode.NOTHING_TO_REVIEW)  # a lesson shows its own text
        if read.finished:
            raise Conflict(ErrorCode.SESSION_FINISHED)
        if read.explanation:
            return self._result(read.ctx, self._repo.lesson(lesson_id), round_done=False)
        key, graph, level = read.key, read.ctx.graph, read.complexity
        earlier = self._session.scalars(
            select(LessonRow)
            .where(
                LessonRow.curriculum_id == read.ctx.id,
                LessonRow.concept_key == key,
                LessonRow.explanation.is_not(None),
                LessonRow.id != lesson_id,
            )
            .order_by(LessonRow.created_at.desc())
            .limit(1)
        ).first()
        if earlier is not None:
            explanation, example = earlier.explanation, earlier.example
            new_terms, sources = list(earlier.new_terms), list(earlier.sources)
            sources_failed, written = earlier.sources_failed, False
        else:
            cleared = read.ctx.learner.cleared()
            self._end_read()
            content = self._tutor.write_lesson(graph, key, cleared, (), (), level)
            explanation, example = content.explanation, content.example
            new_terms, sources, written = list(content.new_terms), [], True
            sources_failed = False  # written without searching, not after a failed search

        lesson = self._lock(read)
        lesson.explanation, lesson.example = explanation, example
        lesson.new_terms, lesson.sources = new_terms, sources
        lesson.sources_failed = sources_failed
        self._session.commit()
        audit.record(
            audit.Kind.ACTION,
            f"Reviewed the lesson on {key} during a {read.reason.value} check",
            data={"concept": key, "reason": read.reason.value, "written": written},
            lesson_id=lesson.id,
        )
        return self._result(read.ctx, lesson, round_done=False)

    def advance(self, lesson_id: uuid.UUID) -> NextResult:
        """Leave a lesson the tutor is confident about, and go on to what's next."""
        lesson = self._repo.lesson(lesson_id)
        set_ids(lesson_id=lesson.id)
        ctx = self._map(lesson.curriculum_id)
        standing = ctx.learner.standing(lesson.concept_key)
        if not self._policies.session.can_advance(Reason(lesson.reason), standing):
            raise Conflict(ErrorCode.NOT_CONFIDENT_YET)
        if lesson.finished_at is None:
            lesson.finished_at = self._clock()
            lesson.passed = True
            self._session.commit()
        audit.record(audit.Kind.ACTION, f"Advanced past {lesson.concept_key}", lesson_id=lesson.id)
        return self._path().next(lesson.curriculum_id)

    def resources(self, lesson_id: uuid.UUID) -> LessonResources:
        """Practice ideas and links for a lesson, generated once per link source and cached."""
        lesson = self._repo.lesson(lesson_id)
        set_ids(lesson_id=lesson.id)
        ctx = self._map(lesson.curriculum_id, active=False)
        source = ctx.curriculum.resource_links
        cached = LessonResources.model_validate(lesson.resources) if lesson.resources else None
        if cached is not None and cached.source == source:
            return cached
        key, graph, cleared = lesson.concept_key, ctx.graph, ctx.learner.cleared()
        level = Complexity(ctx.curriculum.complexity)
        self._end_read()
        resources = self._tutor.suggest_resources(graph, key, cleared, source, level)  # type: ignore[arg-type]
        self._repo.lesson(lesson_id, for_update=True).resources = resources.model_dump()
        self._session.commit()
        return resources

    # --- answering the check ---

    def _answer(self, read: _Read, answer: str, latency_ms: int | None) -> ReplyResult:
        graph, key, policy = read.ctx.graph, read.key, self._policies.session
        round_messages = [m for m in read.messages[read.round_start :] if m.mode == "answer"]
        transcript = [Turn(m.role, m.text) for m in round_messages]
        transcript.append(Turn("learner", answer))
        must_finish = policy.must_finish_round(read.reason, read.follow_ups)
        learner_before = copy.deepcopy(read.ctx.learner)
        checks = self._policies.checks
        # The round open now was aimed at this point when it was asked: the rounds haven't
        # changed since, so the policy names the same one.
        point = checks.next_point(read.check)
        self._end_read()

        turn = self._tutor.continue_check(
            graph,
            key,
            transcript,
            must_finish,
            read.complexity,
            read.taught,
            read.point_text(point),
        )
        if not turn.done:
            lesson = self._lock(read)
            self._append(lesson, Message("learner", answer), Message("tutor", turn.reply))
            lesson.follow_ups += 1
            self._record_event(read, "answer", latency_ms, score=None)
            self._session.commit()
            audit.record(
                audit.Kind.RESULT,
                f"Follow-up asked on {key} (score so far {turn.score:.2f})",
                data={
                    "concept": key,
                    "reason": read.reason.value,
                    "done": False,
                    "score": turn.score,
                    "follow_ups": lesson.follow_ups,
                },
                sensitive={"answer": answer, "follow_up": turn.reply},
            )
            return self._result(read.ctx, lesson, round_done=False)

        # Grade on a copy first: a lesson continues with a new question, which the tutor
        # writes for what the learner knows *after* this round, before anything is saved.
        now = self._clock()
        graded = GradedRound(point, turn.score)
        check = read.check.after(graded)
        by_average = (
            learner_before.average_after(key, turn.score) >= learner_before.policy.mastery_threshold
        )
        passes = None if is_quick_check(read.reason) else checks.passes(check, by_average)
        preview = copy.deepcopy(learner_before)
        policy.grade_round(graph, preview, key, read.reason, turn.score, now, passes)
        next_question = None
        if policy.asks_again(read.reason, preview.standing(key)):
            next_question = self._tutor.write_check_question(
                graph,
                key,
                preview.cleared(),
                read.complexity,
                read.taught,
                read.point_text(checks.next_point(check)),
                read.asked,
            )

        lesson = self._lock(read)
        read.ctx.forget_learner()  # re-read the learner in this transaction, then grade it
        learner = read.ctx.learner
        outcome = policy.grade_round(graph, learner, key, read.reason, turn.score, now, passes)
        curriculum = read.ctx.curriculum
        if outcome.probe_known is not None:
            curriculum.probe_results = {**curriculum.probe_results, key: outcome.probe_known}
        self._repo.save_learner(read.ctx.id, learner)
        if curriculum.focus_concept == key and learner.standing(key) is Standing.PASSED:
            set_focus(curriculum, None)

        if outcome.counted and not is_quick_check(read.reason):
            record_round(lesson, graded)  # practice after passing doesn't count (D34)
        lesson.score = turn.score
        lesson.misconceptions = turn.misconceptions
        lesson.passed = learner.standing(key) is Standing.PASSED
        self._append(lesson, Message("learner", answer), Message("tutor", turn.reply))
        if is_quick_check(read.reason):
            lesson.finished_at = now
        elif next_question is None:  # passed: the learner picks more questions or moving on
            lesson.question_open = False
        else:  # keep the lesson going with a fresh question from a new angle
            self._open_round(lesson, next_question)
        self._record_event(read, "answer", latency_ms, score=turn.score)
        self._session.commit()

        changed = {
            k: f"{s.standing.value} → {learner.standing(k).value}"
            for k, s in learner_before.states().items()
            if s.standing is not learner.standing(k)
        }
        changed |= {
            k: f"new → {s.standing.value}"
            for k, s in learner.states().items()
            if k not in learner_before.states()
        }
        audit.record(
            audit.Kind.RESULT,
            f"{read.reason.value} round on {key}: score {turn.score:.2f} → "
            f"{learner.standing(key).value}{'' if outcome.counted else ' (practice)'}",
            data={
                "concept": key,
                "reason": read.reason.value,
                "done": True,
                "score": turn.score,
                "practice": not outcome.counted,
                "confidence": policy.confidence(learner, key),
                "key_point": point,
                "key_points": len(read.check.points),
                "standing_changes": changed,
                "focus_after": curriculum.focus_concept,
            },
            sensitive={
                "round": [
                    *(m.to_json() for m in round_messages),
                    Message("learner", answer).to_json(),
                ],
                "feedback": turn.reply,
                "misconceptions": turn.misconceptions,
            },
        )
        learned = (
            not is_quick_check(read.reason)
            and learner_before.standing(key) is not Standing.PASSED
            and learner.standing(key) is Standing.PASSED
        )
        result = self._result(read.ctx, lesson, round_done=True)
        if learned and self._policies.continuous_placement:
            result = replace(result, reassess=read.ctx.id)
        return result

    # --- asking the tutor ---

    def _ask(self, read: _Read, question: str) -> ReplyResult:
        graph, key, learner = read.ctx.graph, read.key, read.ctx.learner
        # The whole lesson conversation: the learner's check answers show what they already
        # understand, which the answer should build on.
        history = [Turn(m.role, m.text, m.mode) for m in read.messages]
        cleared, existing = learner.cleared(), read.sources
        self._end_read()

        def discuss(sources: list[Source], may_search: bool):
            return self._tutor.discuss(
                graph,
                key,
                question,
                cleared,
                read.explanation,
                history,
                read.complexity,
                sources=sources,
                may_search=may_search,
            )

        reply, found = discuss(existing, may_search=True), []
        if reply.search_query:  # the lesson's sources don't cover it: look it up (D33)
            found = citations.unseen(
                existing, self._tutor.find_answer_sources(graph, key, question, reply.search_query)
            )
            if found:
                reply = discuss([*existing, *found], may_search=False)
        [answer], sources = citations.cite([reply.answer], existing, found)

        lesson = self._lock(read)
        self._append(lesson, Message("learner", question, "ask"), Message("tutor", answer, "ask"))
        lesson.sources = [source.to_json() for source in sources]
        about = reply.about_concept_id
        parked = about != key and learner.standing(about) is not Standing.PASSED
        if parked:  # it'll come up properly in that concept's lesson
            self._session.add(
                ParkedQuestionRow(
                    curriculum_id=read.ctx.id,
                    concept_key=about,
                    question=question,
                    short_answer=answer,
                    asked_at=self._clock(),
                )
            )
        self._record_event(read, "ask", None, score=None)
        self._session.commit()
        audit.record(
            audit.Kind.ACTION,
            f"Asked a question during {key} (about {about})",
            data={"concept": key, "about": about, "parked": parked},
            sensitive={"question": question, "answer": answer},
        )
        return self._result(read.ctx, lesson, round_done=False)

    # --- helpers ---

    def _read(self, lesson_id: uuid.UUID) -> _Read:
        lesson = self._repo.lesson(lesson_id)
        set_ids(lesson_id=lesson.id)
        ctx = self._map(lesson.curriculum_id)  # not theirs: "not found"
        return _Read(
            ctx=ctx,
            lesson_id=lesson.id,
            version=lesson.version,
            key=lesson.concept_key,
            reason=Reason(lesson.reason),
            explanation=lesson.explanation,
            messages=messages(lesson.messages),
            round_start=lesson.round_start,
            follow_ups=lesson.follow_ups,
            mastered_before=ctx.learner.standing(lesson.concept_key) is Standing.PASSED,
            finished=lesson.finished_at is not None,
            question_open=lesson.question_open,
            complexity=Complexity(ctx.curriculum.complexity),
            reading=self._gauge.reading(),
            sources=[Source.from_json(s) for s in lesson.sources],
            check=lesson_check(lesson),
            asked=questions_asked(lesson),
        )

    def _lock(self, read: _Read) -> LessonRow:
        """Lock the lesson for writing; refuse if another reply changed it meanwhile."""
        lesson = self._repo.lesson(read.lesson_id, for_update=True)
        finished = lesson.finished_at is not None
        if lesson.version != read.version or finished != read.finished:
            self._session.rollback()
            raise Conflict(ErrorCode.CHANGED_MEANWHILE)
        lesson.version += 1
        return lesson

    @staticmethod
    def _append(lesson: LessonRow, *new: Message) -> None:
        lesson.messages = [*lesson.messages, *(m.to_json() for m in new)]

    @classmethod
    def _open_round(cls, lesson: LessonRow, question: str) -> None:
        cls._append(lesson, Message("tutor", question))
        record_question(lesson, question)
        lesson.round_start = len(lesson.messages) - 1
        lesson.follow_ups = 0
        lesson.question_open = True

    def _record_event(
        self, read: _Read, kind: ChatMode, latency_ms: int | None, score: float | None
    ) -> None:
        self._session.add(
            StudyEventRow(
                occurred_at=self._clock(),
                curriculum_id=read.ctx.id,
                lesson_id=read.lesson_id,
                concept_key=read.key,
                kind=kind,
                reason=read.reason.value,
                mastered_before=read.mastered_before,
                score=score,
                latency_ms=latency_ms if kind == "answer" else None,
                load=read.reading.load,
                zone=read.reading.zone.value,
            )
        )
        self._gauge.invalidate()

    def _result(self, ctx: MapContext, lesson: LessonRow, round_done: bool) -> ReplyResult:
        learner: LearnerModel = ctx.learner
        graph: ConceptGraph = ctx.graph
        return ReplyResult(
            session=self._path().session_view(ctx, lesson),
            round_done=round_done,
            passed=learner.standing(lesson.concept_key) is Standing.PASSED,
            status=status(graph, learner, lesson.concept_key),
        )

    def _path(self) -> Path:
        return self._sibling(Path)
