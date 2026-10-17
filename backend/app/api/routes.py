"""HTTP routes. Endpoints are plain `def`: LLM calls are blocking, so FastAPI runs them in its
threadpool instead of stalling the event loop."""

import uuid

from fastapi import APIRouter, BackgroundTasks, status

from app.api.deps import Generator, Scorer, Service
from app.api.schemas import (
    ApproveRequest,
    AssessmentOut,
    ConceptKeyRequest,
    CreateCurriculumRequest,
    CurriculumOut,
    CurriculumSummary,
    LoadOut,
    NextOut,
    QuestionOut,
    QuestionRequest,
    ReplyOut,
    ReplyRequest,
    SettingsRequest,
)
from app.tutor.resources import LessonResources

router = APIRouter(prefix="/api")


@router.get("/curricula")
def list_curricula(service: Service) -> list[CurriculumSummary]:
    return [CurriculumSummary.of(row) for row in service.list_curricula()]


@router.post("/curricula", status_code=status.HTTP_202_ACCEPTED)
def create_curriculum(
    body: CreateCurriculumRequest,
    service: Service,
    generator: Generator,
    background: BackgroundTasks,
) -> CurriculumSummary:
    """Starts generating the map; poll GET /curricula/{id} to watch it grow."""
    curriculum = service.start_curriculum(body.topic)
    background.add_task(generator.run, curriculum.id)
    return CurriculumSummary.of(curriculum)


@router.get("/curricula/{curriculum_id}")
def get_curriculum(
    curriculum_id: uuid.UUID, service: Service, scorer: Scorer, background: BackgroundTasks
) -> CurriculumOut:
    view = service.get_curriculum(curriculum_id)
    if scorer.needs_scoring(view.curriculum):  # maps made before scores existed
        background.add_task(scorer.run, curriculum_id)
    return CurriculumOut.of_view(view)


@router.post("/curricula/{curriculum_id}/approve")
def approve_curriculum(
    curriculum_id: uuid.UUID, body: ApproveRequest, service: Service
) -> CurriculumOut:
    return CurriculumOut.of_view(service.approve(curriculum_id, body.branch_mode))


@router.put("/curricula/{curriculum_id}/settings")
def update_settings(
    curriculum_id: uuid.UUID, body: SettingsRequest, service: Service
) -> CurriculumOut:
    return CurriculumOut.of_view(
        service.update_settings(curriculum_id, body.branch_mode, body.resource_links)
    )


@router.delete("/curricula/{curriculum_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_curriculum(curriculum_id: uuid.UUID, service: Service) -> None:
    service.delete(curriculum_id)


@router.post("/curricula/{curriculum_id}/next")
def next_step(curriculum_id: uuid.UUID, service: Service) -> NextOut:
    return NextOut.of(service.next(curriculum_id))


@router.post("/curricula/{curriculum_id}/choose")
def choose(curriculum_id: uuid.UUID, body: ConceptKeyRequest, service: Service) -> NextOut:
    return NextOut.of(service.choose(curriculum_id, body.concept_key))


@router.post("/curricula/{curriculum_id}/start")
def start_concept(curriculum_id: uuid.UUID, body: ConceptKeyRequest, service: Service) -> NextOut:
    return NextOut.of(service.start_concept(curriculum_id, body.concept_key))


@router.post("/curricula/{curriculum_id}/move-on")
def move_on(curriculum_id: uuid.UUID, body: ConceptKeyRequest, service: Service) -> CurriculumOut:
    return CurriculumOut.of_view(service.move_on(curriculum_id, body.concept_key))


@router.post("/lessons/{lesson_id}/reply")
def reply(lesson_id: uuid.UUID, body: ReplyRequest, service: Service) -> ReplyOut:
    return ReplyOut.of(service.reply(lesson_id, body.message, body.mode, body.latency_ms))


@router.get("/load")
def load(service: Service) -> LoadOut:
    """The learning gauge, across all maps: how close the learner is to diminishing returns."""
    return LoadOut.of(service.load_reading())


@router.get("/lessons/{lesson_id}/resources")
def lesson_resources(lesson_id: uuid.UUID, service: Service) -> LessonResources:
    """Practice ideas and further-reading links for a lesson (generated on first request)."""
    return service.lesson_resources(lesson_id)


@router.post("/lessons/{lesson_id}/advance")
def advance(lesson_id: uuid.UUID, service: Service) -> NextOut:
    """Leave a lesson the tutor is confident about and get what's next."""
    return NextOut.of(service.advance(lesson_id))


@router.post("/curricula/{curriculum_id}/questions")
def ask_question(curriculum_id: uuid.UUID, body: QuestionRequest, service: Service) -> QuestionOut:
    return QuestionOut.of(service.ask_question(curriculum_id, body.question))


@router.post("/curricula/{curriculum_id}/assessment")
def start_assessment(curriculum_id: uuid.UUID, service: Service) -> AssessmentOut:
    """Start (or resume) a brief placement conversation."""
    return AssessmentOut.of(service.start_assessment(curriculum_id))


@router.post("/assessments/{assessment_id}/reply")
def reply_assessment(
    assessment_id: uuid.UUID, body: ReplyRequest, service: Service
) -> AssessmentOut:
    return AssessmentOut.of(service.reply_assessment(assessment_id, body.message))


@router.post("/assessments/{assessment_id}/finish")
def finish_assessment(assessment_id: uuid.UUID, service: Service) -> AssessmentOut:
    """Place the learner now with what the conversation has shown so far."""
    return AssessmentOut.of(service.finish_assessment(assessment_id))
