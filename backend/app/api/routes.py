"""HTTP routes. Endpoints are plain `def`: LLM calls are blocking, so FastAPI runs them in its
threadpool instead of stalling the event loop."""

import uuid

from fastapi import APIRouter, status

from app.api.deps import (
    AdvisorDep,
    AssessmentsDep,
    CreatingCurriculaDep,
    CurriculaDep,
    GaugeDep,
    Jobs,
    LearnerDep,
    LessonsDep,
    ModelCall,
    PathDep,
    PrincipalDep,
    TangentsDep,
)
from app.api.schemas import (
    AdvisorConceptOut,
    AdvisorMessageOut,
    ApproveRequest,
    AssessmentOut,
    AssessmentReplyRequest,
    ConceptKeyRequest,
    CourseOut,
    CreateCurriculumRequest,
    CurriculumOut,
    CurriculumSummary,
    LoadOut,
    NextOut,
    QuestionOut,
    QuestionRequest,
    ReplyOut,
    ReplyRequest,
    RevisitOut,
    SettingsRequest,
    SourceOut,
)
from app.learning.jobs import Job, JobKind
from app.tutor.resources import LessonResources
from app.urls import safe_url

router = APIRouter(prefix="/api")


@router.get("/curricula")
def list_curricula(curricula: CurriculaDep) -> list[CurriculumSummary]:
    return [CurriculumSummary.of(view) for view in curricula.list()]


@router.get("/courses")
def courses(curricula: CurriculaDep) -> list[CourseOut]:
    """The learner's maps with where they are in each, for "My courses" (D39)."""
    return [CourseOut.of(c) for c in curricula.courses()]


@router.post("/curricula", status_code=status.HTTP_202_ACCEPTED)
def create_curriculum(
    body: CreateCurriculumRequest,
    curricula: CreatingCurriculaDep,
    learner: LearnerDep,
    jobs: Jobs,
) -> CurriculumSummary:
    """Starts generating the map; poll GET /curricula/{id} to watch it grow."""
    curriculum = curricula.start(body.topic)
    jobs.submit(Job(JobKind.GENERATE_MAP, curriculum.id, learner.settings.audit_level))
    return CurriculumSummary.of(curriculum)


@router.get("/curricula/{curriculum_id}")
def get_curriculum(curriculum_id: uuid.UUID, curricula: CurriculaDep) -> CurriculumOut:
    """Polled while a map grows, so it only reads: GETs never write or spend (review B4)."""
    return CurriculumOut.of_view(curricula.get(curriculum_id))


@router.post("/curricula/{curriculum_id}/approve")
def approve_curriculum(
    curriculum_id: uuid.UUID, body: ApproveRequest, curricula: CurriculaDep
) -> CurriculumOut:
    return CurriculumOut.of_view(curricula.approve(curriculum_id, body.branch_mode))


@router.put("/curricula/{curriculum_id}/settings")
def update_settings(
    curriculum_id: uuid.UUID, body: SettingsRequest, curricula: CurriculaDep
) -> CurriculumOut:
    return CurriculumOut.of_view(
        curricula.update_settings(
            curriculum_id, body.branch_mode, body.resource_links, body.complexity
        )
    )


@router.delete("/curricula/{curriculum_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_curriculum(curriculum_id: uuid.UUID, curricula: CurriculaDep) -> None:
    curricula.delete(curriculum_id)


@router.post("/curricula/{curriculum_id}/next", dependencies=[ModelCall])
def next_step(
    curriculum_id: uuid.UUID,
    path: PathDep,
    principal: PrincipalDep,
    jobs: Jobs,
) -> NextOut:
    result = path.next(curriculum_id)
    # Maps made before scores existed get scored once (D24); usually just one read.
    jobs.submit(Job(JobKind.SCORE_MAP, curriculum_id, principal.settings.audit_level))
    return NextOut.of(result)


@router.post("/curricula/{curriculum_id}/choose", dependencies=[ModelCall])
def choose(curriculum_id: uuid.UUID, body: ConceptKeyRequest, path: PathDep) -> NextOut:
    return NextOut.of(path.choose(curriculum_id, body.concept_key))


@router.post("/curricula/{curriculum_id}/start", dependencies=[ModelCall])
def start_concept(curriculum_id: uuid.UUID, body: ConceptKeyRequest, path: PathDep) -> NextOut:
    return NextOut.of(path.start_concept(curriculum_id, body.concept_key))


@router.get("/curricula/{curriculum_id}/concepts/{concept_key}/history")
def revisit(curriculum_id: uuid.UUID, concept_key: str, path: PathDep) -> RevisitOut:
    """A learned concept's lesson and the checks since, for going back over it."""
    return RevisitOut.of(path.revisit(curriculum_id, concept_key))


@router.post("/curricula/{curriculum_id}/move-on")
def move_on(curriculum_id: uuid.UUID, body: ConceptKeyRequest, path: PathDep) -> CurriculumOut:
    return CurriculumOut.of_view(path.move_on(curriculum_id, body.concept_key))


@router.post("/lessons/{lesson_id}/reply", dependencies=[ModelCall])
def reply(
    lesson_id: uuid.UUID,
    body: ReplyRequest,
    lessons: LessonsDep,
    principal: PrincipalDep,
    jobs: Jobs,
) -> ReplyOut:
    result = lessons.reply(lesson_id, body.message, body.mode, body.latency_ms)
    if result.reassess is not None:  # a lesson was learned: revise placement (D24)
        jobs.submit(Job(JobKind.REASSESS, result.reassess, principal.settings.audit_level))
    return ReplyOut.of(result)


@router.post("/lessons/{lesson_id}/more", dependencies=[ModelCall])
def more_questions(lesson_id: uuid.UUID, lessons: LessonsDep) -> ReplyOut:
    """A passed lesson: another question from a new angle, on the learner's request."""
    return ReplyOut.of(lessons.more(lesson_id))


@router.post("/lessons/{lesson_id}/rewrite", dependencies=[ModelCall])
def rewrite_lesson(lesson_id: uuid.UUID, lessons: LessonsDep) -> ReplyOut:
    """After the map's level changed: the open lesson, and a question waiting at the start of
    a round, rewritten at the new level (D54)."""
    return ReplyOut.of(lessons.rewrite(lesson_id))


@router.get("/load")
def load(gauge: GaugeDep) -> LoadOut:
    """The learning gauge, across all maps: how close the learner is to diminishing returns."""
    return LoadOut.of(gauge.reading())


@router.post("/lessons/{lesson_id}/resources")  # writes on first use: not a GET (review B4)
def lesson_resources(lesson_id: uuid.UUID, lessons: LessonsDep) -> LessonResources:
    """Practice ideas and further-reading links for a lesson (generated on first request)."""
    return lessons.resources(lesson_id)


@router.post("/lessons/{lesson_id}/advance", dependencies=[ModelCall])
def advance(lesson_id: uuid.UUID, lessons: LessonsDep) -> NextOut:
    """Leave a lesson the tutor is confident about and get what's next."""
    return NextOut.of(lessons.advance(lesson_id))


@router.post("/curricula/{curriculum_id}/questions", dependencies=[ModelCall])
def ask_question(
    curriculum_id: uuid.UUID, body: QuestionRequest, tangents: TangentsDep
) -> QuestionOut:
    return QuestionOut.of(tangents.ask(curriculum_id, body.question))


# --- the course advisor (D59) ---


@router.get("/curricula/{curriculum_id}/advisor")
def advisor_history(
    curriculum_id: uuid.UUID, advisor: AdvisorDep, curricula: CurriculaDep
) -> list[AdvisorMessageOut]:
    return _advisor_out(advisor.history(curriculum_id), curricula, curriculum_id)


@router.post("/curricula/{curriculum_id}/advisor", dependencies=[ModelCall])
def ask_advisor(
    curriculum_id: uuid.UUID, body: QuestionRequest, advisor: AdvisorDep, curricula: CurriculaDep
) -> list[AdvisorMessageOut]:
    """A question about the course as a whole; returns the question and the answer."""
    return _advisor_out(advisor.ask(curriculum_id, body.question), curricula, curriculum_id)


@router.delete("/curricula/{curriculum_id}/advisor", status_code=status.HTTP_204_NO_CONTENT)
def clear_advisor(curriculum_id: uuid.UUID, advisor: AdvisorDep) -> None:
    advisor.clear(curriculum_id)


def _advisor_out(messages, curricula, curriculum_id: uuid.UUID) -> list[AdvisorMessageOut]:
    titles = {c.key: c.title for c in curricula.get(curriculum_id).concepts}
    return [
        AdvisorMessageOut(
            role=m.role,
            text=m.text,
            concepts=[AdvisorConceptOut(key=k, title=titles[k]) for k in m.concepts if k in titles],
            sources=[
                SourceOut(number=n, url=safe_url(s.url) or "", title=s.title)
                for n, s in enumerate(m.sources, 1)
            ],
        )
        for m in messages
    ]


@router.post("/curricula/{curriculum_id}/assessment", dependencies=[ModelCall])
def start_assessment(curriculum_id: uuid.UUID, assessments: AssessmentsDep) -> AssessmentOut:
    """Start (or resume) a brief placement conversation."""
    return AssessmentOut.of(assessments.start(curriculum_id))


@router.post("/assessments/{assessment_id}/reply", dependencies=[ModelCall])
def reply_assessment(
    assessment_id: uuid.UUID, body: AssessmentReplyRequest, assessments: AssessmentsDep
) -> AssessmentOut:
    return AssessmentOut.of(assessments.reply(assessment_id, body.message))


@router.post("/assessments/{assessment_id}/finish", dependencies=[ModelCall])
def finish_assessment(assessment_id: uuid.UUID, assessments: AssessmentsDep) -> AssessmentOut:
    """Place the learner now with what the conversation has shown so far."""
    return AssessmentOut.of(assessments.finish(assessment_id))
