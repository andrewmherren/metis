"""HTTP routes. Endpoints are plain `def`: LLM calls are blocking, so FastAPI runs them in its
threadpool instead of stalling the event loop."""

import uuid
from contextlib import suppress
from typing import Annotated

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.accounts.features import Feature, has
from app.accounts.invites import Invites, NotInvited
from app.api.deps import (
    AdvisorDep,
    AssessmentsDep,
    CreatingCurriculaDep,
    CurriculaDep,
    GaugeDep,
    Jobs,
    LearnerDep,
    LessonsDep,
    MemberDep,
    ModelCall,
    PathDep,
    PersonalInfoDep,
    PrincipalDep,
    SharingDep,
    TangentsDep,
    get_invites,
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
    ShareOut,
    ShareRequest,
    SourceOut,
)
from app.config import get_settings
from app.db import get_session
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


def _topic_checked(
    body: CreateCurriculumRequest, personal_info: PersonalInfoDep, _: MemberDep
) -> None:
    """Before a visitor becomes an anonymous learner: a topic sent back for the learner to
    decide on mustn't leave a learner behind each time (D62)."""
    personal_info.check(body.topic, field="topic", where="topic", decision=body.decision())


@router.post(
    "/curricula", status_code=status.HTTP_202_ACCEPTED, dependencies=[Depends(_topic_checked)]
)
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
            curriculum_id,
            body.branch_mode,
            body.resource_links,
            body.complexity,
            body.review_mode,
            body.review_limit,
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
    personal_info: PersonalInfoDep,
) -> ReplyOut:
    personal_info.check(
        body.message,
        field="message",
        where="lesson",
        decision=body.decision(),
        lesson_id=lesson_id,
    )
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


@router.post("/lessons/{lesson_id}/review", dependencies=[ModelCall])
def review_lesson(lesson_id: uuid.UUID, lessons: LessonsDep) -> ReplyOut:
    """During a quick check: the lesson on its idea to look back at, the one the learner had
    or one written now if placement skipped it (D68)."""
    return ReplyOut.of(lessons.review(lesson_id))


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
    curriculum_id: uuid.UUID,
    body: QuestionRequest,
    tangents: TangentsDep,
    personal_info: PersonalInfoDep,
) -> QuestionOut:
    personal_info.check(
        body.question,
        field="question",
        where="question",
        decision=body.decision(),
        curriculum_id=curriculum_id,
    )
    return QuestionOut.of(tangents.ask(curriculum_id, body.question))


# --- sharing a course (D60) ---


@router.post("/curricula/{curriculum_id}/shares", status_code=status.HTTP_201_CREATED)
def share_course(
    curriculum_id: uuid.UUID,
    body: ShareRequest,
    sharing: SharingDep,
    invites: Annotated[Invites, Depends(get_invites)],
    principal: MemberDep,
    session: Annotated[Session, Depends(get_session)],
) -> ShareOut:
    """Offer a copy of the map by email. The answer is the same whether or not the email has
    an account, so this can't be used to find out who's registered."""
    share = sharing.share(curriculum_id, body.email)
    sender = principal.email or "Someone"
    app_name = get_settings().app_name
    if invites.accounts_with_email(share.email):
        invites.notify(
            share.email,
            f"{sender} shared a course with you",
            f'{sender} shared the course "{share.title}" with you on {app_name}. Accept it '
            'under "Shared with you" on My courses.',
        )
    elif principal.learner_id is not None and has(session, principal, Feature.INVITES):
        # If their invites are used up, the share waits all the same.
        with suppress(NotInvited):
            invites.add_for(
                share.email,
                principal.learner_id,
                principal.email,
                note=f'{sender} shared the course "{share.title}" with you on {app_name}. '
                "Once you've joined, it's waiting under \"Shared with you\" on My courses.",
            )
    return ShareOut.of(share)


@router.get("/curricula/{curriculum_id}/shares")
def course_shares(curriculum_id: uuid.UUID, sharing: SharingDep) -> list[ShareOut]:
    """Offers of this map not answered yet."""
    return [ShareOut.of(s) for s in sharing.outgoing(curriculum_id)]


@router.delete("/shares/{share_id}", status_code=status.HTTP_204_NO_CONTENT)
def withdraw_share(share_id: uuid.UUID, sharing: SharingDep) -> None:
    sharing.withdraw(share_id)


@router.get("/shares")
def shared_with_me(sharing: SharingDep) -> list[ShareOut]:
    return [ShareOut.of(s) for s in sharing.incoming()]


@router.post("/shares/{share_id}/accept")
def accept_share(share_id: uuid.UUID, sharing: SharingDep) -> CurriculumSummary:
    """A copy of the map, as a draft of the learner's own."""
    return CurriculumSummary.of(sharing.accept(share_id))


@router.post("/shares/{share_id}/decline", status_code=status.HTTP_204_NO_CONTENT)
def decline_share(share_id: uuid.UUID, sharing: SharingDep) -> None:
    sharing.decline(share_id)


# --- the course advisor (D59) ---


@router.get("/curricula/{curriculum_id}/advisor")
def advisor_history(
    curriculum_id: uuid.UUID, advisor: AdvisorDep, curricula: CurriculaDep
) -> list[AdvisorMessageOut]:
    return _advisor_out(advisor.history(curriculum_id), curricula, curriculum_id)


@router.post("/curricula/{curriculum_id}/advisor", dependencies=[ModelCall])
def ask_advisor(
    curriculum_id: uuid.UUID,
    body: QuestionRequest,
    advisor: AdvisorDep,
    curricula: CurriculaDep,
    personal_info: PersonalInfoDep,
) -> list[AdvisorMessageOut]:
    """A question about the course as a whole; returns the question and the answer."""
    personal_info.check(
        body.question,
        field="question",
        where="advisor",
        decision=body.decision(),
        curriculum_id=curriculum_id,
    )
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
    assessment_id: uuid.UUID,
    body: AssessmentReplyRequest,
    assessments: AssessmentsDep,
    personal_info: PersonalInfoDep,
) -> AssessmentOut:
    personal_info.check(
        body.message,
        field="message",
        where="assessment",
        decision=body.decision(),
        assessment_id=assessment_id,
    )
    return AssessmentOut.of(assessments.reply(assessment_id, body.message))


@router.post("/assessments/{assessment_id}/finish", dependencies=[ModelCall])
def finish_assessment(assessment_id: uuid.UUID, assessments: AssessmentsDep) -> AssessmentOut:
    """Place the learner now with what the conversation has shown so far."""
    return AssessmentOut.of(assessments.finish(assessment_id))
