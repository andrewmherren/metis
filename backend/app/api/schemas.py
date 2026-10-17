"""API request/response shapes (the contract the React app codes against)."""

import uuid
from dataclasses import asdict
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.engine import LoadReading
from app.learning import (
    ChoiceView,
    ConceptView,
    CurriculumView,
    QuestionResult,
    ReplyResult,
    SessionView,
)
from app.learning.service import assessment_questions_left
from app.models import AssessmentRow, CurriculumRow

ConceptStatus = Literal["locked", "available", "learning", "passed", "skipped", "unproven"]
CurriculumStatus = Literal["generating", "draft", "active", "failed"]
BranchMode = Literal["branch", "fork"]
SessionReason = Literal["new", "continue", "review", "verify", "probe", "retrieval"]


class CreateCurriculumRequest(BaseModel):
    topic: str


class ApproveRequest(BaseModel):
    branch_mode: BranchMode = "branch"


class SettingsRequest(BaseModel):
    branch_mode: BranchMode | None = None
    resource_links: Literal["search", "model"] | None = None


class ConceptKeyRequest(BaseModel):
    concept_key: str


class ReplyRequest(BaseModel):
    message: str
    mode: Literal["answer", "ask"] = "answer"  # answer the check, or ask the tutor
    # Question shown → first keystroke, counting only time the page was visible (D26)
    latency_ms: int | None = Field(default=None, ge=0, le=3_600_000)


class QuestionRequest(BaseModel):
    question: str


class CurriculumSummary(BaseModel):
    id: uuid.UUID
    topic: str
    status: CurriculumStatus
    created_at: datetime

    @classmethod
    def of(cls, row: CurriculumRow) -> "CurriculumSummary":
        return cls(id=row.id, topic=row.topic, status=row.status, created_at=row.created_at)


class ConceptOut(BaseModel):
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
    tags: list[str]  # on branch options: "Most important next", "Elective", ...

    @classmethod
    def of(cls, view: ConceptView) -> "ConceptOut":
        return cls(**{**vars(view), "tags": list(view.tags)})


class CurriculumOut(CurriculumSummary):
    error: str | None
    branch_mode: BranchMode
    resource_links: Literal["search", "model"]
    focus_concept: str | None
    current_concept: str | None
    lessons_to_goal: int | None  # fewest lessons to an idea serving the learner's goal
    recommended_to_goal: int | None  # lessons to cover all the essentials for their goal
    concepts: list[ConceptOut]

    @classmethod
    def of_view(cls, view: CurriculumView) -> "CurriculumOut":
        row = view.curriculum
        return cls(
            id=row.id,
            topic=row.topic,
            status=row.status,
            created_at=row.created_at,
            error=row.error,
            branch_mode=row.branch_mode,
            resource_links=row.resource_links,
            focus_concept=row.focus_concept,
            current_concept=view.current_concept,
            lessons_to_goal=view.lessons_to_goal,
            recommended_to_goal=view.recommended_to_goal,
            concepts=[ConceptOut.of(c) for c in view.concepts],
        )


class Message(BaseModel):
    role: Literal["tutor", "learner"]
    text: str
    mode: Literal["answer", "ask"] = "answer"


class UpNextOut(BaseModel):
    """A preview of where leaving the lesson leads (a hint; the real pick happens then)."""

    kind: Literal["lesson", "choice", "done"]
    concept_key: str | None
    reason: SessionReason | None
    options: list[str]


class LessonOut(BaseModel):
    """A learning session: for new/continue an ongoing lesson with check rounds and Q&A;
    for probe/review/verify a single quick check."""

    id: uuid.UUID
    concept_key: str
    reason: SessionReason
    why: str  # learner-facing reason this session was picked
    explanation: str | None
    example: str | None
    new_terms: list[str]
    gaps: list[str]  # uncovered prerequisites the lesson bridges
    messages: list[Message]
    finished: bool
    confidence: float  # the tutor's confidence (0..1) that the learner has this concept
    can_advance: bool  # confident enough to move on (lessons only)
    up_next: UpNextOut | None  # lessons only

    @classmethod
    def of(cls, view: SessionView) -> "LessonOut":
        row = view.lesson
        return cls(
            id=row.id,
            concept_key=row.concept_key,
            reason=row.reason,
            why=row.why,
            explanation=row.explanation,
            example=row.example,
            new_terms=row.new_terms,
            gaps=row.gaps,
            messages=[Message(**m) for m in row.messages],
            finished=row.finished_at is not None,
            confidence=view.confidence,
            can_advance=view.can_advance,
            up_next=UpNextOut(**{**vars(view.up_next), "options": list(view.up_next.options)})
            if view.up_next
            else None,
        )


class NextOut(BaseModel):
    """What happens next: a session, a choice of direction, or everything is done."""

    kind: Literal["lesson", "choice", "done"]
    lesson: LessonOut | None = None
    options: list[ConceptOut] = []
    suggested: str | None = None  # at a choice: the recommended option ("Suggest a path")
    suggestion_reason: str | None = None

    @classmethod
    def of(cls, result: SessionView | ChoiceView | None) -> "NextOut":
        if result is None:
            return cls(kind="done")
        if isinstance(result, ChoiceView):
            return cls(
                kind="choice",
                options=[ConceptOut.of(o) for o in result.options],
                suggested=result.suggested,
                suggestion_reason=result.reason,
            )
        return cls(kind="lesson", lesson=LessonOut.of(result))


class ReplyOut(BaseModel):
    lesson: LessonOut
    round_done: bool  # a check round finished (feedback given; a new question may follow)
    passed: bool
    status: ConceptStatus
    can_move_on: bool

    @classmethod
    def of(cls, result: ReplyResult) -> "ReplyOut":
        return cls(
            lesson=LessonOut.of(result.session),
            round_done=result.round_done,
            passed=result.passed,
            status=result.status,
            can_move_on=result.can_move_on,
        )


class QuestionOut(BaseModel):
    concept_key: str
    concept_title: str
    short_answer: str
    parked: bool

    @classmethod
    def of(cls, result: QuestionResult) -> "QuestionOut":
        return cls(**vars(result))


class AssessmentOut(BaseModel):
    """A placement conversation (TECH_SPEC D22)."""

    id: uuid.UUID
    messages: list[Message]
    finished: bool
    questions_left: int
    level: str | None
    summary: str | None
    placed: list[str]  # concepts now marked "skipped ahead"

    @classmethod
    def of(cls, row: AssessmentRow) -> "AssessmentOut":
        return cls(
            id=row.id,
            messages=[Message(**m) for m in row.messages],
            finished=row.finished_at is not None,
            questions_left=assessment_questions_left(row),
            level=row.level,
            summary=row.summary,
            placed=row.placed,
        )


class LoadOut(BaseModel):
    """The learning gauge (TECH_SPEC D26): advisory, never blocks anything."""

    load: float  # 0-100
    zone: Literal["green", "yellow", "red"]
    reason: str
    session_minutes: float
    today_minutes: float
    daily_low: bool  # the day's reserve is nearly spent

    @classmethod
    def of(cls, reading: LoadReading) -> "LoadOut":
        return cls(**{**asdict(reading), "zone": reading.zone.value})
