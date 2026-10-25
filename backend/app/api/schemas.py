"""API request/response shapes: the contract the React app codes against.

The frontend's TypeScript types are generated from the OpenAPI schema these produce
(`npm run gen:api`), so the two can't drift (TECH_SPEC D31). Responses are built from the
use cases' plain views; nothing here touches the database.
"""

import uuid
from dataclasses import asdict
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.api import wording
from app.domain import ChatMode, Complexity, ConceptStatus, CurriculumStatus, LinkSource, Role
from app.domain import Message as DomainMessage
from app.engine import BranchMode, LoadReading, Reason, ReviewMode, RouteTag
from app.learning import (
    AssessmentView,
    ChoiceView,
    ConceptView,
    CourseView,
    CurriculumSummaryView,
    CurriculumView,
    NextResult,
    PastSession,
    QuestionResult,
    ReplyResult,
    RestView,
    RevisitView,
    SessionView,
    UpNext,
)
from app.learning.sharing import ShareView
from app.privacy.guard import Decision
from app.privacy.scanners import Kind

# --- requests ---
# Hard caps on every free-text field (review S8). The use cases check the real limits with a
# friendly message (MAX_TOPIC_LENGTH, MAX_TEXT_LENGTH); these stop oversized bodies earlier.
TEXT_CAP = 8000
KEY_CAP = 100


class PersonalInfoDecisionIn(BaseModel):
    """The learner's answer after being asked about personal information (D62)."""

    choice: Literal["send", "removed"]  # sent as written, or with it taken out
    kinds: list[Kind] = Field(max_length=len(Kind))

    def decision(self) -> Decision:
        return Decision(self.choice, self.kinds)


class Checked(BaseModel):
    """A request carrying the learner's own words: checked for personal information first.
    Absent until the learner has been asked (D62)."""

    personal_info: PersonalInfoDecisionIn | None = None

    def decision(self) -> Decision | None:
        return self.personal_info.decision() if self.personal_info else None


class CreateCurriculumRequest(Checked):
    topic: str = Field(max_length=2000)


class ApproveRequest(BaseModel):
    branch_mode: BranchMode = "branch"


class SettingsRequest(BaseModel):
    branch_mode: BranchMode | None = None
    resource_links: LinkSource | None = None
    complexity: Complexity | None = None  # how demanding lessons are (D28)
    review_mode: ReviewMode | None = None  # how due reviews are spread (D73)
    review_limit: Literal[0, 3, 5, 10] | None = None  # reviews a day; 0: no limit


class ConceptKeyRequest(BaseModel):
    concept_key: str = Field(max_length=KEY_CAP)


class ReplyRequest(Checked):
    message: str = Field(max_length=TEXT_CAP)
    mode: ChatMode = "answer"  # answer the check, or ask the tutor
    # Question shown → first keystroke, counting only time the page was visible (D26)
    latency_ms: int | None = Field(default=None, ge=0, le=3_600_000)


class AssessmentReplyRequest(Checked):
    message: str = Field(max_length=TEXT_CAP)


class QuestionRequest(Checked):
    question: str = Field(max_length=TEXT_CAP)


# --- responses ---


class Out(BaseModel):
    """Response base: every field is always present in the JSON, so the generated
    TypeScript types mark none of them optional."""

    model_config = ConfigDict(json_schema_serialization_defaults_required=True)


class CurriculumSummary(Out):
    id: uuid.UUID
    topic: str  # what the learner asked for (up to 1,000 characters)
    title: str  # a short name for lists and headings
    status: CurriculumStatus
    created_at: datetime

    @classmethod
    def of(cls, view: CurriculumSummaryView) -> CurriculumSummary:
        return cls(
            id=view.id,
            topic=view.topic,
            title=view.title,
            status=view.status,
            created_at=view.created_at,
        )


class CourseOut(Out):
    """A course on "My courses" (TECH_SPEC D39)."""

    id: uuid.UUID
    title: str
    topic: str  # the learner's own description of what they wanted
    status: CurriculumStatus
    created_at: datetime
    concepts: int
    learned: int
    current_title: str | None
    lessons_to_goal: int | None
    recommended_to_goal: int | None
    last_studied_at: datetime | None

    @classmethod
    def of(cls, view: CourseView) -> CourseOut:
        return cls.model_validate(asdict(view))


class RouteTagOut(Out):
    code: RouteTag
    label: str


class ConceptOut(Out):
    key: str
    title: str
    area: str
    summary: str
    why_it_matters: str
    prerequisites: list[str]
    status: ConceptStatus
    mastery: float
    review_due: bool
    importance: int  # 1 (elective) .. 5 (essential)
    goal_relevance: int  # 0 (unrelated to their topic) .. 5 (answers it directly)
    priority: float  # 0-100, personal
    tags: list[RouteTagOut]  # on branch options only

    @classmethod
    def of(cls, view: ConceptView) -> ConceptOut:
        tags = [RouteTagOut(code=t, label=wording.ROUTE_TAGS[t]) for t in view.tags]
        return cls(**{**vars(view), "tags": tags})


class CurriculumOut(CurriculumSummary):
    error: str | None
    branch_mode: BranchMode
    resource_links: LinkSource
    complexity: Complexity
    review_mode: ReviewMode  # how due reviews are spread (D73)
    review_limit: int  # reviews a day; 0: no limit
    focus_concept: str | None
    current_concept: str | None
    lessons_to_goal: int | None  # fewest lessons to an idea serving the learner's goal
    recommended_to_goal: int | None  # lessons to cover all the essentials for their goal
    concepts: list[ConceptOut]

    @classmethod
    def of_view(cls, view: CurriculumView) -> CurriculumOut:
        return cls(
            id=view.id,
            topic=view.topic,
            title=view.title,
            status=view.status,
            created_at=view.created_at,
            error=wording.map_error(view.error),
            branch_mode=view.branch_mode,
            resource_links=view.resource_links,
            complexity=view.complexity,
            review_mode=view.review_mode,
            review_limit=view.review_limit or 0,
            focus_concept=view.focus_concept,
            current_concept=view.current_concept,
            lessons_to_goal=view.lessons_to_goal,
            recommended_to_goal=view.recommended_to_goal,
            concepts=[ConceptOut.of(c) for c in view.concepts],
        )


class Message(Out):
    role: Role
    text: str
    mode: ChatMode

    @classmethod
    def of(cls, message: DomainMessage) -> Message:
        return cls(role=message.role, text=message.text, mode=message.mode)


class UpNextOut(Out):
    """A preview of where leaving the lesson leads (a hint; the real pick happens then)."""

    kind: Literal["lesson", "choice", "rest", "done"]
    concept_key: str | None
    reason: Reason | None
    options: list[str]

    @classmethod
    def of(cls, view: UpNext) -> UpNextOut:
        return cls(
            kind=view.kind,
            concept_key=view.concept_key,
            reason=view.reason,
            options=list(view.options),
        )


class SourceOut(Out):
    number: int  # cited in the text as [number]
    url: str
    title: str


class ShareRequest(BaseModel):
    email: str = Field(max_length=320)


class ShareOut(Out):
    """A course offered to someone (TECH_SPEC D60)."""

    id: uuid.UUID
    email: str  # who it's for
    from_email: str | None  # who it's from
    title: str
    ideas: int
    created_at: datetime

    @classmethod
    def of(cls, share: ShareView) -> ShareOut:
        return cls(**asdict(share))


class AdvisorConceptOut(Out):
    key: str
    title: str


class AdvisorMessageOut(Out):
    """A message in the course advisor conversation (TECH_SPEC D59)."""

    role: str  # learner | advisor
    text: str
    concepts: list[AdvisorConceptOut]  # ideas on the map whose lessons go deeper
    sources: list[SourceOut]  # cited as [n] in the text


class LessonOut(Out):
    """A learning session: for new/continue an ongoing lesson with check rounds and Q&A;
    for the quick checks (review, verify, probe, retrieval) a single round."""

    id: uuid.UUID
    concept_key: str
    reason: Reason
    why: str  # learner-facing reason this session was picked
    explanation: str | None
    example: str | None
    new_terms: list[str]
    gaps: list[str]  # uncovered prerequisites the lesson bridges
    sources: list[SourceOut]  # cited as [n] in the explanation, example and replies (D33)
    sources_failed: bool  # the web search failed, so there are none this time (D88)
    messages: list[Message]
    finished: bool
    question_open: bool  # a check question waits; if not, "More questions" or "Next lesson"
    confidence: float  # the tutor's confidence (0..1) that the learner has this concept
    question_number: int | None  # "Question 2 of 3" while a lesson's check counts (D65)
    questions: int | None
    is_quick_check: bool  # one round; no Answer/Ask switch or lesson controls
    can_advance: bool  # "Next lesson" is open
    can_move_on: bool  # "Move on anyway" is open
    up_next: UpNextOut | None  # lessons only
    level: Complexity | None  # written at; differs from the map's after a change (D54)
    rewritten_at: int | None  # the chat marks a rewrite before this message

    @classmethod
    def of(cls, view: SessionView) -> LessonOut:
        return cls(
            id=view.id,
            concept_key=view.concept_key,
            reason=view.reason,
            why=wording.why(view.why, view.why_area),
            explanation=view.explanation,
            example=view.example,
            new_terms=view.new_terms,
            gaps=view.gaps,
            sources=[SourceOut(number=s.number, url=s.url, title=s.title) for s in view.sources],
            sources_failed=view.sources_failed,
            messages=[Message.of(m) for m in view.messages],
            finished=view.finished,
            question_open=view.question_open,
            level=view.level,
            rewritten_at=view.rewritten_at,
            confidence=view.confidence,
            question_number=view.question_number,
            questions=view.questions,
            is_quick_check=view.is_quick_check,
            can_advance=view.can_advance,
            can_move_on=view.can_move_on,
            up_next=UpNextOut.of(view.up_next) if view.up_next else None,
        )


class NextOut(Out):
    """What happens next: a session, a choice of direction, a rest until later (today's
    reviews are done, or the next is due later: D73), or everything is done."""

    kind: Literal["lesson", "choice", "rest", "done"]
    lesson: LessonOut | None = None
    options: list[ConceptOut] = []
    suggested: str | None = None  # at a choice: the recommended option ("Suggest a path")
    suggestion_reason: str | None = None
    limit_reached: bool = False  # rest: today's reviews are done
    next_at: datetime | None = None  # rest: when there's something to do again

    @classmethod
    def of(cls, result: NextResult) -> NextOut:
        if result is None:
            return cls(kind="done")
        if isinstance(result, RestView):
            return cls(kind="rest", limit_reached=result.limit_reached, next_at=result.next_at)
        if isinstance(result, ChoiceView):
            return cls(
                kind="choice",
                options=[ConceptOut.of(o) for o in result.options],
                suggested=result.suggested,
                suggestion_reason=wording.suggestion(
                    result.suggestion_target_title, result.suggestion_target == result.suggested
                ),
            )
        return cls(kind="lesson", lesson=LessonOut.of(result))


class ReplyOut(Out):
    lesson: LessonOut
    round_done: bool  # a check round finished (feedback given; a new question may follow)
    passed: bool
    status: ConceptStatus

    @classmethod
    def of(cls, result: ReplyResult) -> ReplyOut:
        return cls(
            lesson=LessonOut.of(result.session),
            round_done=result.round_done,
            passed=result.passed,
            status=result.status,
        )


class PastSessionOut(Out):
    reason: Reason
    finished_at: datetime
    messages: list[Message]
    passed: bool | None

    @classmethod
    def of(cls, past: PastSession) -> PastSessionOut:
        return cls(
            reason=past.reason,
            finished_at=past.finished_at,
            messages=[Message.of(m) for m in past.messages],
            passed=past.passed,
        )


class RevisitOut(Out):
    """A learned concept as the learner left it. No lesson: offer a practice check."""

    lesson: LessonOut | None
    earlier: list[PastSessionOut]  # reviews and other sessions on it, oldest first

    @classmethod
    def of(cls, view: RevisitView) -> RevisitOut:
        return cls(
            lesson=LessonOut.of(view.lesson) if view.lesson else None,
            earlier=[PastSessionOut.of(p) for p in view.earlier],
        )


class QuestionOut(Out):
    concept_key: str
    concept_title: str
    short_answer: str
    parked: bool

    @classmethod
    def of(cls, result: QuestionResult) -> QuestionOut:
        return cls(**vars(result))


class AssessmentOut(Out):
    """A placement conversation (TECH_SPEC D22)."""

    id: uuid.UUID
    messages: list[Message]
    finished: bool
    questions_left: int
    level: str | None
    summary: str | None
    placed: list[str]  # concepts now marked "skipped ahead"

    @classmethod
    def of(cls, view: AssessmentView) -> AssessmentOut:
        return cls(**{**vars(view), "messages": [Message.of(m) for m in view.messages]})


class LoadOut(Out):
    """The learning gauge (TECH_SPEC D26): advisory, never blocks anything."""

    load: float  # 0-100
    zone: Literal["green", "yellow", "red"]
    reason_code: str
    reason: str
    session_minutes: float
    today_minutes: float
    daily_low: bool  # the day's reserve is nearly spent

    @classmethod
    def of(cls, reading: LoadReading) -> LoadOut:
        return cls(
            load=reading.load,
            zone=reading.zone.value,
            reason_code=reading.reason.value,
            reason=wording.load_reason(reading),
            session_minutes=reading.session_minutes,
            today_minutes=reading.today_minutes,
            daily_low=reading.daily_low,
        )
