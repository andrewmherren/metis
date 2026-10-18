from collections.abc import Iterator
from datetime import UTC, datetime
from functools import lru_cache
from typing import Annotated

from fastapi import Depends, Request, Response
from fastapi.concurrency import run_in_threadpool
from sqlalchemy.orm import Session

from app.accounts import (
    COOKIE,
    COOKIE_MAX_AGE,
    IdentityProvider,
    Learners,
    Principal,
    identity_provider,
)
from app.accounts.usage import UsageMeter
from app.api.limits import InFlight, WriteRateLimit
from app.audit.context import set_ids
from app.config import get_settings
from app.db import get_session, session_factory
from app.learning import (
    Assessments,
    Clock,
    Curricula,
    CurriculumGenerator,
    CurriculumScorer,
    Feedback,
    LearningGauge,
    LearningPolicies,
    Lessons,
    Path,
    Reassessor,
    SessionFactory,
    Tangents,
    build_policies,
)
from app.learning.base import UseCase
from app.tutor import Tutor
from app.tutor.factory import Tutors, build_tutors


@lru_cache
def get_tutors() -> Tutors:
    """One model connection for the app; each learner's tutor uses their profile (D32) and
    is metered against their daily budget (review S1)."""
    settings = get_settings()
    meter = UsageMeter(session_factory(), get_policies().usage, get_clock(), settings.llm_provider)
    return build_tutors(settings, meter)


def _tutor_for(principal: Principal, tutors: Tutors) -> Tutor:
    return tutors.for_learner(
        principal.learner_id, principal.model_profile, principal.kind, principal.plan
    )


@lru_cache
def get_in_flight() -> InFlight:
    return InFlight(get_settings().model_calls_in_flight)


@lru_cache
def get_write_limit() -> WriteRateLimit:
    return WriteRateLimit(get_settings().writes_per_minute_per_ip)


@lru_cache
def get_policies() -> LearningPolicies:
    """Every swappable rule, built from settings once (code review #9)."""
    return build_policies(get_settings())


@lru_cache
def get_identity() -> IdentityProvider | None:
    """Verifies sign-in tokens; None when accounts are off (TECH_SPEC D27)."""
    return identity_provider(get_settings())


def get_clock() -> Clock:
    return lambda: datetime.now(UTC)


def get_session_factory() -> SessionFactory:
    """For work that outlives the request (background generation)."""
    return session_factory()


def get_learners(
    session: Annotated[Session, Depends(get_session)],
    clock: Annotated[Clock, Depends(get_clock)],
    identity: Annotated[IdentityProvider | None, Depends(get_identity)],
) -> Learners:
    return Learners(session, clock, identity)


async def get_principal(
    request: Request, learners: Annotated[Learners, Depends(get_learners)]
) -> Principal:
    """Who's asking: an account (bearer token), an anonymous learner (cookie), or a visitor.

    Async on purpose: the audit level set here must be visible to the endpoint, and context
    variables only flow forward from the request's own task.
    """
    principal = await run_in_threadpool(
        learners.resolve, bearer_token(request), request.cookies.get(COOKIE)
    )
    set_ids(level=principal.settings.audit_level)
    return principal


async def get_learner(
    response: Response,
    principal: Annotated[Principal, Depends(get_principal)],
    learners: Annotated[Learners, Depends(get_learners)],
) -> Principal:
    """Like get_principal, but a visitor becomes an anonymous learner (and gets a cookie)."""
    if principal.learner_id is not None:
        return principal
    principal, token = await run_in_threadpool(learners.create_anonymous)
    response.set_cookie(
        COOKIE,
        token,
        max_age=COOKIE_MAX_AGE,
        httponly=True,
        samesite="lax",
        secure=get_settings().cookie_secure,
    )
    set_ids(level=principal.settings.audit_level)
    return principal


def one_model_request_at_a_time(
    principal: Annotated[Principal, Depends(get_principal)],
    in_flight: Annotated[InFlight, Depends(get_in_flight)],
) -> Iterator[None]:
    """For routes that may call the model: a learner's next request waits its turn (S2)."""
    with in_flight.hold(principal.learner_id):
        yield


def bearer_token(request: Request) -> str | None:
    header = request.headers.get("Authorization", "")
    scheme, _, token = header.partition(" ")
    return token if scheme.lower() == "bearer" and token else None


def _use_case[T: UseCase](cls: type[T], principal_dep=get_principal):
    def build(
        session: Annotated[Session, Depends(get_session)],
        tutors: Annotated[Tutors, Depends(get_tutors)],
        clock: Annotated[Clock, Depends(get_clock)],
        policies: Annotated[LearningPolicies, Depends(get_policies)],
        principal: Annotated[Principal, Depends(principal_dep)],
    ) -> T:
        return cls(session, _tutor_for(principal, tutors), clock, policies, principal)

    return build


def get_generator(
    factory: Annotated[SessionFactory, Depends(get_session_factory)],
    tutors: Annotated[Tutors, Depends(get_tutors)],
    clock: Annotated[Clock, Depends(get_clock)],
    learner: Annotated[Principal, Depends(get_learner)],
) -> CurriculumGenerator:
    return CurriculumGenerator(factory, _tutor_for(learner, tutors), clock)


def get_scorer(
    factory: Annotated[SessionFactory, Depends(get_session_factory)],
    tutors: Annotated[Tutors, Depends(get_tutors)],
    clock: Annotated[Clock, Depends(get_clock)],
    principal: Annotated[Principal, Depends(get_principal)],
) -> CurriculumScorer:
    return CurriculumScorer(factory, _tutor_for(principal, tutors), clock)


def get_reassessor(
    factory: Annotated[SessionFactory, Depends(get_session_factory)],
    tutors: Annotated[Tutors, Depends(get_tutors)],
    clock: Annotated[Clock, Depends(get_clock)],
    principal: Annotated[Principal, Depends(get_principal)],
) -> Reassessor:
    return Reassessor(factory, _tutor_for(principal, tutors), clock)


ModelCall = Depends(one_model_request_at_a_time)
PrincipalDep = Annotated[Principal, Depends(get_principal)]
LearnerDep = Annotated[Principal, Depends(get_learner)]
LearnersDep = Annotated[Learners, Depends(get_learners)]
CurriculaDep = Annotated[Curricula, Depends(_use_case(Curricula))]
CreatingCurriculaDep = Annotated[Curricula, Depends(_use_case(Curricula, get_learner))]
PathDep = Annotated[Path, Depends(_use_case(Path))]
LessonsDep = Annotated[Lessons, Depends(_use_case(Lessons))]
AssessmentsDep = Annotated[Assessments, Depends(_use_case(Assessments))]
TangentsDep = Annotated[Tangents, Depends(_use_case(Tangents))]
GaugeDep = Annotated[LearningGauge, Depends(_use_case(LearningGauge))]
FeedbackDep = Annotated[Feedback, Depends(_use_case(Feedback))]
Generator = Annotated[CurriculumGenerator, Depends(get_generator)]
Scorer = Annotated[CurriculumScorer, Depends(get_scorer)]
ReassessorDep = Annotated[Reassessor, Depends(get_reassessor)]
