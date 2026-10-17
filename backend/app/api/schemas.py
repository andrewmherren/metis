"""API request/response shapes (the contract the React app codes against)."""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel

from app.learning import ChoiceView, ConceptView, CurriculumView, QuestionResult, ReplyResult
from app.models import CurriculumRow, LessonRow

ConceptStatus = Literal["locked", "available", "learning", "passed", "skipped", "unproven"]
CurriculumStatus = Literal["generating", "draft", "active", "failed"]
BranchMode = Literal["branch", "fork"]


class CreateCurriculumRequest(BaseModel):
    topic: str


class ApproveRequest(BaseModel):
    branch_mode: BranchMode = "branch"


class SettingsRequest(BaseModel):
    branch_mode: BranchMode


class ConceptKeyRequest(BaseModel):
    concept_key: str


class ReplyRequest(BaseModel):
    message: str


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

    @classmethod
    def of(cls, view: ConceptView) -> "ConceptOut":
        return cls(**vars(view))


class CurriculumOut(CurriculumSummary):
    error: str | None
    branch_mode: BranchMode
    focus_concept: str | None
    current_concept: str | None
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
            focus_concept=row.focus_concept,
            current_concept=view.current_concept,
            concepts=[ConceptOut.of(c) for c in view.concepts],
        )


class Message(BaseModel):
    role: Literal["tutor", "learner"]
    text: str


class LessonOut(BaseModel):
    """A learning session: a lesson (for new/continue) followed by a check conversation."""

    id: uuid.UUID
    concept_key: str
    reason: Literal["new", "continue", "review", "verify", "probe"]
    explanation: str | None
    example: str | None
    new_terms: list[str]
    gaps: list[str]  # uncovered prerequisites the lesson bridges
    messages: list[Message]
    finished: bool

    @classmethod
    def of(cls, row: LessonRow) -> "LessonOut":
        return cls(
            id=row.id,
            concept_key=row.concept_key,
            reason=row.reason,
            explanation=row.explanation,
            example=row.example,
            new_terms=row.new_terms,
            gaps=row.gaps,
            messages=[Message(**m) for m in row.messages],
            finished=row.finished_at is not None,
        )


class NextOut(BaseModel):
    """What happens next: a session, a choice of direction, or everything is done."""

    kind: Literal["lesson", "choice", "done"]
    lesson: LessonOut | None = None
    options: list[ConceptOut] = []

    @classmethod
    def of(cls, result: LessonRow | ChoiceView | None) -> "NextOut":
        if result is None:
            return cls(kind="done")
        if isinstance(result, ChoiceView):
            return cls(kind="choice", options=[ConceptOut.of(o) for o in result.options])
        return cls(kind="lesson", lesson=LessonOut.of(result))


class ReplyOut(BaseModel):
    lesson: LessonOut
    done: bool
    passed: bool | None
    status: ConceptStatus
    can_move_on: bool

    @classmethod
    def of(cls, result: ReplyResult) -> "ReplyOut":
        return cls(
            lesson=LessonOut.of(result.lesson),
            done=result.done,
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
