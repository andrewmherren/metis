"""What the use cases return: plain values, built inside the service (TECH_SPEC D31).

No ORM rows cross this boundary, so the API never depends on the database schema and nothing
can lazy-load outside a session. Learner-facing wording isn't here either: reasons are codes,
phrased at the API edge (app/api/wording.py).
"""

import uuid
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Literal

from app.domain import Complexity, ConceptStatus, CurriculumStatus, LinkSource, Message
from app.engine import BranchMode, Reason, ReviewMode, RouteTag


class WhyCode(StrEnum):
    """Why a session was picked (shown above it, phrased at the edge)."""

    CHOSEN = "chosen"  # the learner clicked or chose it
    NEXT_IN_AREA = "next_in_area"
    CONTINUE = "continue"
    REVIEW = "review"
    VERIFY = "verify"
    PROBE = "probe"
    RETRIEVAL = "retrieval"
    RETRIEVAL_RESET = "retrieval_reset"  # an early review because the gauge left green
    PRACTICE = "practice"  # the learner clicked something they've already passed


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
    tags: tuple[RouteTag, ...] = ()  # only on branch options


@dataclass(frozen=True)
class CurriculumSummaryView:
    id: uuid.UUID
    topic: str
    title: str  # what lists and headings show: the map's short name, or else its topic
    status: CurriculumStatus
    created_at: datetime


@dataclass(frozen=True)
class CurriculumView(CurriculumSummaryView):
    error: str | None
    branch_mode: BranchMode
    resource_links: LinkSource
    complexity: Complexity
    review_mode: ReviewMode  # how due reviews are spread (D73)
    review_limit: int | None  # reviews a day; None: no limit
    focus_concept: str | None
    current_concept: str | None
    concepts: list[ConceptView]
    lessons_to_goal: int | None = None  # nearest idea serving the learner's goal (TECH_SPEC D25)
    recommended_to_goal: int | None = None  # all the essentials for their goal (TECH_SPEC D25)
    needs_scoring: bool = False  # an older map without importance scores (D24)


@dataclass(frozen=True)
class CourseView:
    """A map on the learner's "My courses" page (TECH_SPEC D39): where they are in it."""

    id: uuid.UUID
    title: str
    topic: str  # what they asked for: the course's description
    status: CurriculumStatus
    created_at: datetime
    concepts: int
    learned: int  # passed or skipped ahead
    current_title: str | None  # the idea they're on, if any
    lessons_to_goal: int | None
    recommended_to_goal: int | None
    last_studied_at: datetime | None


@dataclass(frozen=True)
class ChoiceView:
    options: list[ConceptView]
    suggested: str  # the option "Suggest a path" recommends
    suggestion_target: str  # the important concept it leads to (may be itself)
    suggestion_target_title: str


@dataclass(frozen=True)
class UpNext:
    """A preview of the step after the current lesson (a hint; nothing is decided yet)."""

    kind: Literal["lesson", "choice", "rest", "done"]
    concept_key: str | None = None
    reason: Reason | None = None
    options: tuple[str, ...] = ()  # at a choice


@dataclass(frozen=True)
class CitedSource:
    """A source a lesson cites as [number]."""

    number: int
    url: str
    title: str


@dataclass(frozen=True)
class SessionView:
    """An open (or just finished) session, with what the learner can do next."""

    id: uuid.UUID
    concept_key: str
    reason: Reason
    why: WhyCode | None
    why_area: str  # the concept's branch, for "the next step in {area}"
    explanation: str | None
    example: str | None
    new_terms: list[str]
    gaps: list[str]  # uncovered prerequisites the lesson bridges
    sources: list[CitedSource]  # what the lesson and its replies cite, by number (D33)
    messages: list[Message]
    finished: bool
    question_open: bool  # a check question waits; False: "More questions" or "Next lesson"
    confidence: float  # 0..1: the tutor's confidence that the learner has this concept
    question_number: int | None  # "Question 2 of 3" while a lesson's check counts (D65)
    questions: int | None
    is_quick_check: bool  # a single round (review, verify, probe, retrieval)
    can_advance: bool  # "Next lesson"
    can_move_on: bool  # "Move on anyway"
    up_next: UpNext | None = None  # lessons only: where leaving would lead (TECH_SPEC D25)
    level: Complexity | None = None  # the level it was written at (D54)
    rewritten_at: int | None = None  # the message a rewrite came before
    sources_failed: bool = False  # the web search failed: no sources this time (D88)


@dataclass(frozen=True)
class PastSession:
    """A finished session shown when the learner revisits a concept: a review, say."""

    reason: Reason
    finished_at: datetime
    messages: list[Message]
    passed: bool | None


@dataclass(frozen=True)
class RevisitView:
    """A concept the learner has learned, as they left it (TECH_SPEC D34).

    `lesson` is the latest lesson that taught it, which still takes questions; None when it
    was never taught here (passed by a check), and the learner gets a practice check instead.
    `earlier` holds every other session on it with the learner's answers, oldest first.
    """

    lesson: SessionView | None
    earlier: list[PastSession]


@dataclass(frozen=True)
class ReplyResult:
    session: SessionView
    round_done: bool  # a check round just finished (vs. a follow-up, or an "ask" reply)
    passed: bool
    status: ConceptStatus
    reassess: uuid.UUID | None = None  # a lesson was just learned: revise this map's placement


@dataclass(frozen=True)
class QuestionResult:
    concept_key: str
    concept_title: str
    short_answer: str
    parked: bool  # False when the concept is already passed: nothing to wait for


@dataclass(frozen=True)
class AssessmentView:
    id: uuid.UUID
    messages: list[Message]
    finished: bool
    questions_left: int
    level: str | None
    summary: str | None
    placed: list[str] = field(default_factory=list)  # concepts now "skipped ahead"


@dataclass(frozen=True)
class RestView:
    """Nothing to do in this course right now (TECH_SPEC D73)."""

    limit_reached: bool  # today's reviews are done
    next_at: datetime | None  # when there's something again: tomorrow, or the next review


NextResult = SessionView | ChoiceView | RestView | None
