"""HTTP routes. Endpoints are plain `def`: LLM calls are blocking, so FastAPI runs them in its
threadpool instead of stalling the event loop."""

import uuid

from fastapi import APIRouter, status

from app.api.deps import Service
from app.api.schemas import (
    AnswerOut,
    AnswerRequest,
    CreateCurriculumRequest,
    CurriculumOut,
    CurriculumSummary,
    LessonOut,
    NextLessonOut,
    QuestionOut,
    QuestionRequest,
)

router = APIRouter(prefix="/api")


@router.get("/curricula")
def list_curricula(service: Service) -> list[CurriculumSummary]:
    return [CurriculumSummary.of(row) for row in service.list_curricula()]


@router.post("/curricula", status_code=status.HTTP_201_CREATED)
def create_curriculum(body: CreateCurriculumRequest, service: Service) -> CurriculumOut:
    return CurriculumOut.of_view(service.create_curriculum(body.topic))


@router.get("/curricula/{curriculum_id}")
def get_curriculum(curriculum_id: uuid.UUID, service: Service) -> CurriculumOut:
    return CurriculumOut.of_view(service.get_curriculum(curriculum_id))


@router.post("/curricula/{curriculum_id}/approve")
def approve_curriculum(curriculum_id: uuid.UUID, service: Service) -> CurriculumOut:
    return CurriculumOut.of_view(service.approve(curriculum_id))


@router.delete("/curricula/{curriculum_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_curriculum(curriculum_id: uuid.UUID, service: Service) -> None:
    service.delete(curriculum_id)


@router.post("/curricula/{curriculum_id}/lesson")
def current_lesson(curriculum_id: uuid.UUID, service: Service) -> NextLessonOut:
    lesson = service.current_lesson(curriculum_id)
    return NextLessonOut(lesson=LessonOut.of(lesson) if lesson else None)


@router.post("/lessons/{lesson_id}/answer")
def submit_answer(lesson_id: uuid.UUID, body: AnswerRequest, service: Service) -> AnswerOut:
    return AnswerOut.of(service.submit_answer(lesson_id, body.answer))


@router.post("/curricula/{curriculum_id}/questions")
def ask_question(curriculum_id: uuid.UUID, body: QuestionRequest, service: Service) -> QuestionOut:
    return QuestionOut.of(service.ask_question(curriculum_id, body.question))
