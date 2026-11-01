import uuid
from collections.abc import Iterator
from datetime import UTC, datetime
from functools import lru_cache
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import BackgroundTasks, Depends, Request, Response
from fastapi.concurrency import run_in_threadpool
from sqlalchemy.orm import Session

from app.accounts import (
    COOKIE_MAX_AGE,
    IdentityProvider,
    Learners,
    Principal,
    cookie_name,
    identity_provider,
)
from app.accounts.directory import AccountDirectory, account_directory
from app.accounts.email import EmailSender, email_sender
from app.accounts.invites import AccountLocked, Invites
from app.accounts.two_step import TwoStep, two_step
from app.accounts.usage import UsageMeter
from app.accounts.verification import EmailVerifications
from app.analytics.activity import Activity
from app.api.limits import DailyLimit, InFlight, WriteRateLimit, client_address
from app.audit.context import set_ids
from app.config import Settings, get_settings
from app.db import get_session, session_factory
from app.errors import ErrorCode
from app.learning import (
    Assessments,
    Clock,
    Curricula,
    Feedback,
    LearningGauge,
    LearningPolicies,
    Lessons,
    Path,
    SessionFactory,
    Tangents,
    build_policies,
)
from app.learning.advisor import Advisor
from app.learning.base import UseCase
from app.learning.errors import LimitReached
from app.learning.jobs import AfterResponse, JobQueue, JobRunner
from app.learning.sharing import Sharing
from app.legal.agreements import Agreements
from app.privacy.guard import PersonalInfo, Scanners, build_scanners
from app.runtime import RuntimeSettings
from app.tutor import Tutor
from app.tutor.factory import Tutors, build_tutors


@lru_cache
def get_identity() -> IdentityProvider | None:
    """Verifies sign-in tokens; None when accounts are off (TECH_SPEC D27)."""
    return identity_provider(get_settings())


def get_clock() -> Clock:
    return lambda: datetime.now(UTC)


def get_session_factory() -> SessionFactory:
    """For work that outlives the request (background generation)."""
    return session_factory()


# --- settings an admin can change while the app runs (D38), and what's built from them ---


@lru_cache
def get_runtime() -> RuntimeSettings:
    return RuntimeSettings(get_settings())


RuntimeDep = Annotated[RuntimeSettings, Depends(get_runtime)]


def get_current_settings(
    runtime: RuntimeDep, factory: Annotated[SessionFactory, Depends(get_session_factory)]
) -> Settings:
    """.env plus the admin's overrides, re-read every few seconds."""
    return runtime.current(factory)


CurrentSettings = Annotated[Settings, Depends(get_current_settings)]


def get_policies(settings: CurrentSettings, runtime: RuntimeDep) -> LearningPolicies:
    """Every swappable rule, rebuilt only when the settings change (D31, D38)."""
    return runtime.derived("policies", build_policies)


def get_tutors(
    settings: CurrentSettings,
    runtime: RuntimeDep,
    policies: Annotated[LearningPolicies, Depends(get_policies)],
) -> Tutors:
    """One model connection; each learner's tutor uses their profile (D32) and is metered
    against their daily budget (review S1). Rebuilt when the settings change."""

    def build(current: Settings) -> Tutors:
        meter = UsageMeter(session_factory(), policies.usage, get_clock(), current.llm_provider)
        return build_tutors(current, meter)

    return runtime.derived("tutors", build)


def _tutor_for(principal: Principal, tutors: Tutors) -> Tutor:
    return tutors.for_learner(
        principal.learner_id, principal.model_profile, principal.kind, principal.plan
    )


def get_scanners(settings: CurrentSettings, runtime: RuntimeDep) -> Scanners:
    """Personal-info scanners (D62), rebuilt only when the settings change."""
    return runtime.derived("scanners", build_scanners)


def get_in_flight(settings: CurrentSettings, runtime: RuntimeDep) -> InFlight:
    return runtime.derived("in_flight", lambda s: InFlight(s.model_calls_in_flight))


def get_write_limit() -> WriteRateLimit:
    """For the middleware, outside dependency injection: the settings as last read."""
    runtime = get_runtime()
    return runtime.derived("write_limit", lambda s: WriteRateLimit(s.writes_per_minute_per_ip))


def get_learners(
    session: Annotated[Session, Depends(get_session)],
    clock: Annotated[Clock, Depends(get_clock)],
    identity: Annotated[IdentityProvider | None, Depends(get_identity)],
) -> Learners:
    return Learners(session, clock, identity, get_settings().admin_email)


@lru_cache
def get_two_step() -> TwoStep:
    """Two-step sign-in: Cognito's TOTP on AWS, nothing locally (review S18)."""
    return two_step(get_settings())


@lru_cache
def get_directory() -> AccountDirectory:
    """The sign-in provider's accounts, for deleting one (D45)."""
    return account_directory(get_settings())


@lru_cache
def get_mailer() -> EmailSender:
    return email_sender(get_settings())


def get_verifications(
    session: Annotated[Session, Depends(get_session)],
    clock: Annotated[Clock, Depends(get_clock)],
    mailer: Annotated[EmailSender, Depends(get_mailer)],
) -> EmailVerifications:
    settings = get_settings()
    return EmailVerifications(
        session, clock, mailer, settings.app_url, settings.app_name, settings.admin_email
    )


def get_invites(
    session: Annotated[Session, Depends(get_session)],
    clock: Annotated[Clock, Depends(get_clock)],
    mailer: Annotated[EmailSender, Depends(get_mailer)],
) -> Invites:
    settings = get_settings()
    return Invites(session, clock, mailer, settings.app_url, settings.app_name)


async def get_principal_even_if_locked(
    request: Request, learners: Annotated[Learners, Depends(get_learners)]
) -> Principal:
    """Who's asking: an account (bearer token), an anonymous learner (cookie), or a visitor.
    Only for the few routes a locked account may still use (D92); everything else takes
    get_principal.

    Async on purpose: the audit level set here must be visible to the endpoint, and context
    variables only flow forward from the request's own task.
    """
    cookie = request.cookies.get(cookie_name(get_settings().cookie_secure))
    principal = await run_in_threadpool(learners.resolve, bearer_token(request), cookie)
    set_ids(level=principal.settings.audit_level, learner_id=principal.learner_id)
    return principal


def get_principal(
    principal: Annotated[Principal, Depends(get_principal_even_if_locked)],
) -> Principal:
    """Who's asking, refused if an admin locked the account (D61). An allowlist (D92): a
    new route is closed to locked accounts unless it takes PrincipalEvenIfLockedDep."""
    if principal.locked:
        raise AccountLocked(ErrorCode.ACCOUNT_LOCKED)
    return principal


def get_activity(
    session: Annotated[Session, Depends(get_session)],
    clock: Annotated[Clock, Depends(get_clock)],
    settings: CurrentSettings,
) -> Activity:
    return Activity(session, clock, ZoneInfo(settings.analytics_time_zone))


def get_agreements(
    session: Annotated[Session, Depends(get_session)],
    clock: Annotated[Clock, Depends(get_clock)],
) -> Agreements:
    return Agreements(session, clock)


def get_admitted(
    principal: Annotated[Principal, Depends(get_principal)],
    invites: Annotated[Invites, Depends(get_invites)],
    settings: CurrentSettings,
) -> Principal:
    """Like get_principal, for using the app: while it's invite only, only admins and
    invited, proven emails get past here (D38)."""
    invites.check(principal, settings.invite_only)
    return principal


def get_member(
    principal: Annotated[Principal, Depends(get_admitted)],
    agreements: Annotated[Agreements, Depends(get_agreements)],
) -> Principal:
    """Like get_admitted, and agreed to the current terms and privacy policy (D67). A
    visitor has nothing yet: they agree before their first map (get_learner)."""
    if principal.learner_id is not None:
        agreements.check(principal)
    return principal


def get_new_learner_limit(settings: CurrentSettings, runtime: RuntimeDep) -> DailyLimit:
    return runtime.derived("new_learners", lambda s: DailyLimit(s.new_learners_per_address_per_day))


async def _new_anonymous(
    request: Request, response: Response, learners: Learners, new_learners: DailyLimit
) -> Principal:
    """A visitor becomes an anonymous learner, with a cookie. A few a day per address: each
    one comes with its own daily spend (review S20)."""
    if not new_learners.allow(client_address(request)):
        raise LimitReached(ErrorCode.TOO_MANY_NEW_LEARNERS)
    principal, token = await run_in_threadpool(learners.create_anonymous)
    response.set_cookie(
        cookie_name(get_settings().cookie_secure),
        token,
        max_age=COOKIE_MAX_AGE,
        httponly=True,
        samesite="lax",
        secure=get_settings().cookie_secure,
    )
    set_ids(level=principal.settings.audit_level, learner_id=principal.learner_id)
    return principal


async def get_learner(
    request: Request,
    response: Response,
    principal: Annotated[Principal, Depends(get_member)],
    learners: Annotated[Learners, Depends(get_learners)],
    new_learners: Annotated[DailyLimit, Depends(get_new_learner_limit)],
    agreements: Annotated[Agreements, Depends(get_agreements)],
) -> Principal:
    """Like get_member, for making something. A visitor must have agreed to the terms first
    (D67), which makes them an anonymous learner (POST /api/agreements): so with the real
    Agreements, a visitor is refused here."""
    if principal.learner_id is not None:
        return principal
    agreements.check(principal)
    return await _new_anonymous(request, response, learners, new_learners)


async def get_agreeing_learner(
    request: Request,
    response: Response,
    principal: Annotated[Principal, Depends(get_admitted)],
    learners: Annotated[Learners, Depends(get_learners)],
    new_learners: Annotated[DailyLimit, Depends(get_new_learner_limit)],
) -> Principal:
    """Someone agreeing to the terms (D67): a visitor becomes an anonymous learner to
    record it."""
    if principal.learner_id is not None:
        return principal
    return await _new_anonymous(request, response, learners, new_learners)


def one_model_request_at_a_time(
    principal: Annotated[Principal, Depends(get_principal)],
    in_flight: Annotated[InFlight, Depends(get_in_flight)],
) -> Iterator[None]:
    """For routes that may call the model: a learner's next request waits its turn (S2)."""
    with in_flight.hold(principal.learner_id):
        yield


def get_personal_info(
    session: Annotated[Session, Depends(get_session)],
    clock: Annotated[Clock, Depends(get_clock)],
    principal: Annotated[Principal, Depends(get_principal)],
    scanners: Annotated[Scanners, Depends(get_scanners)],
) -> PersonalInfo:
    return PersonalInfo(session, clock, principal, scanners)


def bearer_token(request: Request) -> str | None:
    header = request.headers.get("Authorization", "")
    scheme, _, token = header.partition(" ")
    return token if scheme.lower() == "bearer" and token else None


def _use_case[T: UseCase](cls: type[T], principal_dep=get_member):
    def build(
        session: Annotated[Session, Depends(get_session)],
        tutors: Annotated[Tutors, Depends(get_tutors)],
        clock: Annotated[Clock, Depends(get_clock)],
        policies: Annotated[LearningPolicies, Depends(get_policies)],
        principal: Annotated[Principal, Depends(principal_dep)],
    ) -> T:
        return cls(session, _tutor_for(principal, tutors), clock, policies, principal)

    return build


def job_runner(factory: SessionFactory, tutors: Tutors, clock: Clock) -> JobRunner:
    """Runs a job as the map's owner: their models and their budget."""

    def tutor_for_owner(owner: uuid.UUID | None) -> Tutor:
        with factory() as session:
            principal = Learners(session, clock, None).principal_of(owner)
            session.commit()
        return _tutor_for(principal, tutors)

    return JobRunner(factory, tutor_for_owner, clock)


def get_jobs(
    background: BackgroundTasks,
    factory: Annotated[SessionFactory, Depends(get_session_factory)],
    tutors: Annotated[Tutors, Depends(get_tutors)],
    clock: Annotated[Clock, Depends(get_clock)],
) -> JobQueue:
    """Background work (review A4): in this server after the response, for now."""
    return AfterResponse(background.add_task, job_runner(factory, tutors, clock))


def startup_job_runner() -> JobRunner:
    """The same runner outside any request, for work picked up at startup (D66)."""
    runtime, factory = get_runtime(), get_session_factory()
    settings = get_current_settings(runtime, factory)
    policies = get_policies(settings, runtime)
    return job_runner(factory, get_tutors(settings, runtime, policies), get_clock())


# Released as soon as the route returns, not after its background jobs: a lesson passed
# starts a reassessment that takes seconds, and "Next lesson" mustn't be refused meanwhile.
ModelCall = Depends(one_model_request_at_a_time, scope="function")
PrincipalDep = Annotated[Principal, Depends(get_principal)]
# A locked account may still see its state, take or delete its data (D92): only for those.
PrincipalEvenIfLockedDep = Annotated[Principal, Depends(get_principal_even_if_locked)]
MemberDep = Annotated[Principal, Depends(get_member)]  # may use the app (invite only, D38)
LearnerDep = Annotated[Principal, Depends(get_learner)]
AgreementsDep = Annotated[Agreements, Depends(get_agreements)]
ActivityDep = Annotated[Activity, Depends(get_activity)]  # minutes of use (D70)
LearnersDep = Annotated[Learners, Depends(get_learners)]
CurriculaDep = Annotated[Curricula, Depends(_use_case(Curricula))]
CreatingCurriculaDep = Annotated[Curricula, Depends(_use_case(Curricula, get_learner))]
PathDep = Annotated[Path, Depends(_use_case(Path))]
LessonsDep = Annotated[Lessons, Depends(_use_case(Lessons))]
AssessmentsDep = Annotated[Assessments, Depends(_use_case(Assessments))]
TangentsDep = Annotated[Tangents, Depends(_use_case(Tangents))]
AdvisorDep = Annotated[Advisor, Depends(_use_case(Advisor))]
SharingDep = Annotated[Sharing, Depends(_use_case(Sharing))]
GaugeDep = Annotated[LearningGauge, Depends(_use_case(LearningGauge))]
FeedbackDep = Annotated[Feedback, Depends(_use_case(Feedback, get_principal))]  # open to all
Jobs = Annotated[JobQueue, Depends(get_jobs)]
PersonalInfoDep = Annotated[PersonalInfo, Depends(get_personal_info)]  # ask first (D62)
