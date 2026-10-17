"""API request/response shapes (the contract the React app codes against)."""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel

from app.learning import AnswerResult, CurriculumView, QuestionResult
from app.models import CurriculumRow, LessonRow

ConceptStatus = Literal["locked", "available", "in_progress", "mastered", "review_due"]


class CreateCurriculumRequest(BaseModel):
    topic: str


class AnswerRequest(BaseModel):
    answer: str


class QuestionRequest(BaseModel):
    question: str


class CurriculumSummary(BaseModel):
    id: uuid.UUID
    topic: str
    status: Literal["draft", "active"]
    created_at: datetime

    @classmethod
    def of(cls, row: CurriculumRow) -> "CurriculumSummary":
        return cls(id=row.id, topic=row.topic, status=row.status, created_at=row.created_at)


class ConceptOut(BaseModel):
    key: str
    title: str
    summary: str
    why_it_matters: str
    prerequisites: list[str]
    status: ConceptStatus
    mastery: float


class CurriculumOut(CurriculumSummary):
    concepts: list[ConceptOut]

    @classmethod
    def of_view(cls, view: CurriculumView) -> "CurriculumOut":
        row = view.curriculum
        return cls(
            id=row.id,
            topic=row.topic,
            status=row.status,
            created_at=row.created_at,
            concepts=[ConceptOut(**vars(c)) for c in view.concepts],
        )


class LessonOut(BaseModel):
    id: uuid.UUID
    concept_key: str
    reason: Literal["review", "continue", "new"]
    explanation: str
    example: str
    check_question: str
    new_terms: list[str]

    @classmethod
    def of(cls, row: LessonRow) -> "LessonOut":
        return cls(
            id=row.id,
            concept_key=row.concept_key,
            reason=row.reason,
            explanation=row.explanation,
            example=row.example,
            check_question=row.check_question,
            new_terms=row.new_terms,
        )


class NextLessonOut(BaseModel):
    """`lesson` is null when everything is mastered and no review is due."""

    lesson: LessonOut | None


class AnswerOut(BaseModel):
    score: float
    feedback: str
    misconceptions: list[str]
    mastery: float
    mastered: bool

    @classmethod
    def of(cls, result: AnswerResult) -> "AnswerOut":
        return cls(
            score=result.grade.score,
            feedback=result.grade.feedback,
            misconceptions=result.grade.misconceptions,
            mastery=result.state.mastery,
            mastered=result.mastered,
        )


class QuestionOut(BaseModel):
    concept_key: str
    concept_title: str
    short_answer: str
    parked: bool

    @classmethod
    def of(cls, result: QuestionResult) -> "QuestionOut":
        return cls(**vars(result))
