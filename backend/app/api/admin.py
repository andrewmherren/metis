"""The admin dashboard's API (TECH_SPEC D38). Every route is for admins only (app.admin)."""

import uuid
from collections.abc import Callable
from dataclasses import asdict
from datetime import date, datetime
from typing import Annotated, Any
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, FastAPI, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from starlette.routing import compile_path

from app.accounts.directory import AccountDirectory
from app.accounts.invites import Invite, Invites
from app.accounts.sessions import ADMIN_SIGN_IN_LASTS, signed_in_within
from app.accounts.two_step import TwoStep, TwoStepFailed, admin_refusal
from app.admin import (
    Admin,
    FeatureView,
    FeedbackNote,
    FeedbackSender,
    GroupView,
    KnobView,
    NotAdmin,
    SecretView,
    TimelineEvent,
    UsageSummary,
    UserPage,
    UserView,
)
from app.admin.export import MAX_FULL_NOTES, ExportLevel, feedback_markdown
from app.analytics.engagement import RETENTION_WEEKS
from app.api.deps import (
    PrincipalDep,
    RuntimeDep,
    bearer_token,
    get_clock,
    get_directory,
    get_invites,
    get_session_factory,
    get_two_step,
)
from app.api.schemas import Out
from app.config import get_settings
from app.db import get_session
from app.errors import ErrorCode
from app.learning import Clock, SessionFactory

router = APIRouter(prefix="/api/admin")


def get_admin(
    request: Request,
    principal: PrincipalDep,
    session: Annotated[Session, Depends(get_session)],
    clock: Annotated[Clock, Depends(get_clock)],
    runtime: RuntimeDep,
    factory: Annotated[SessionFactory, Depends(get_session_factory)],
    invites: Annotated[Invites, Depends(get_invites)],
    two_step: Annotated[TwoStep, Depends(get_two_step)],
    directory: Annotated[AccountDirectory, Depends(get_directory)],
) -> Admin:
    """An admin, in a session that signed in with two steps where the provider has them
    (review S18, D48)."""
    if principal.locked:
        raise NotAdmin(ErrorCode.ACCOUNT_LOCKED)
    if principal.is_admin and principal.learner_id is not None and two_step.available:
        token = bearer_token(request) or ""
        try:
            enrolled = two_step.enrolled(principal.learner_id, token)
        except TwoStepFailed:
            enrolled = False
        refusal = admin_refusal(enrolled, principal.two_step_since, principal.signed_in_at)
        if refusal is not None:
            raise NotAdmin(refusal)
    if principal.is_admin and not signed_in_within(
        principal.signed_in_at, clock(), ADMIN_SIGN_IN_LASTS
    ):
        raise NotAdmin(ErrorCode.ADMIN_SIGN_IN_OLD)  # D75
    return Admin(
        session,
        clock,
        principal,
        runtime,
        factory,
        invites,
        directory,
        get_settings().admin_email,
    )


AdminDep = Annotated[Admin, Depends(get_admin)]


# --- settings ---


class KnobOut(Out):
    name: str
    group: str
    label: str
    help: str
    kind: str  # bool | int | float | choice | text
    choices: list[str]
    value: Any
    default: Any  # the .env value
    overridden: bool

    @classmethod
    def of(cls, knob: KnobView) -> KnobOut:
        return cls(**{**asdict(knob), "choices": list(knob.choices)})


class SettingsChange(BaseModel):
    changes: dict[str, Any] = Field(max_length=50)  # name → value; null resets to .env


@router.get("/settings")
def settings(admin: AdminDep) -> list[KnobOut]:
    return [KnobOut.of(k) for k in admin.settings()]


@router.put("/settings")
def change_settings(body: SettingsChange, admin: AdminDep) -> list[KnobOut]:
    return [KnobOut.of(k) for k in admin.change_settings(body.changes)]


# --- model keys (D42): write-only; only the last four characters come back ---


class SecretOut(Out):
    name: str
    label: str
    help: str
    source: str  # dashboard | env | none
    hint: str | None
    updated_at: datetime | None
    readable: bool

    @classmethod
    def of(cls, secret: SecretView) -> SecretOut:
        return cls(**asdict(secret))


class SecretChange(BaseModel):
    value: str = Field(max_length=500)


@router.get("/secrets")
def secrets(admin: AdminDep) -> list[SecretOut]:
    return [SecretOut.of(s) for s in admin.secrets()]


@router.put("/secrets/{name}")
def set_secret(name: str, body: SecretChange, admin: AdminDep) -> list[SecretOut]:
    return [SecretOut.of(s) for s in admin.set_secret(name, body.value)]


@router.delete("/secrets/{name}")
def remove_secret(name: str, admin: AdminDep) -> list[SecretOut]:
    """Back to the .env value, if there is one."""
    return [SecretOut.of(s) for s in admin.set_secret(name, None)]


# --- users (D45) ---


class UserOut(Out):
    id: uuid.UUID
    kind: str  # account | anonymous
    email: str | None
    email_verified: bool
    is_admin: bool
    locked_at: datetime | None  # locked by an admin (D61)
    groups: list[uuid.UUID]  # the user groups they're in (D55)
    model_profile: str | None  # their own AI models (D57); None: the default
    advisor_search: bool  # the course advisor may search the web for them (D59, D96)
    created_at: datetime
    last_seen_at: datetime
    maps: int
    agreed: dict[str, str]  # the newest version agreed to, by document (D67)
    agreed_current: bool  # every current document agreed to

    @classmethod
    def of(cls, user: UserView) -> UserOut:
        return cls(**asdict(user))


class StandingOut(Out):
    """How the users of this kind stand on one document (D67)."""

    kind: str
    title: str
    version: str
    current: int  # agreed to a version that still counts
    behind: int  # agreed only to older versions
    never: int


class UserPageOut(Out):
    users: list[UserOut]
    total: int
    page: int
    page_size: int
    agreements: list[StandingOut]

    @classmethod
    def of(cls, page: UserPage) -> UserPageOut:
        return cls(
            users=[UserOut.of(u) for u in page.users],
            total=page.total,
            page=page.page,
            page_size=page.page_size,
            agreements=[StandingOut(**asdict(s)) for s in page.agreements],
        )


class AdminChange(BaseModel):
    admin: bool


@router.get("/users")
def users(
    admin: AdminDep,
    query: Annotated[str, Query(max_length=200)] = "",
    admins_only: bool = False,
    kind: Annotated[str, Query(pattern="^(account|anonymous|all)$")] = "account",
    page: Annotated[int, Query(ge=1, le=100_000)] = 1,
    not_agreed: bool = False,  # only those yet to agree to a current document (D67)
) -> UserPageOut:
    return UserPageOut.of(admin.users(query, admins_only, kind, page, not_agreed))


@router.put("/users/{learner_id}/admin")
def set_admin(learner_id: uuid.UUID, body: AdminChange, admin: AdminDep) -> UserOut:
    return UserOut.of(admin.set_admin(learner_id, body.admin))


class GroupsChange(BaseModel):
    group_ids: list[uuid.UUID] = Field(max_length=100)


@router.put("/users/{learner_id}/groups")
def set_user_groups(learner_id: uuid.UUID, body: GroupsChange, admin: AdminDep) -> UserOut:
    """Exactly these groups; the Admin group follows the admin rules (D55)."""
    return UserOut.of(admin.set_user_groups(learner_id, body.group_ids))


class ProfileChange(BaseModel):
    profile: str | None = Field(default=None, max_length=32)  # None: the default


@router.put("/users/{learner_id}/profile")
def set_profile(learner_id: uuid.UUID, body: ProfileChange, admin: AdminDep) -> UserOut:
    return UserOut.of(admin.set_profile(learner_id, body.profile))


class AdvisorSearchChange(BaseModel):
    allowed: bool


@router.put("/users/{learner_id}/advisor-search")
def set_advisor_search(
    learner_id: uuid.UUID, body: AdvisorSearchChange, admin: AdminDep
) -> UserOut:
    return UserOut.of(admin.set_advisor_search(learner_id, body.allowed))


class LockChange(BaseModel):
    locked: bool


@router.put("/users/{learner_id}/locked")
def set_locked(learner_id: uuid.UUID, body: LockChange, admin: AdminDep) -> UserOut:
    """Lock an account, signing it out everywhere, or unlock it (D61)."""
    return UserOut.of(admin.set_locked(learner_id, body.locked))


@router.delete("/users/{learner_id}", status_code=204)
def delete_user(learner_id: uuid.UUID, admin: AdminDep) -> None:
    admin.delete_user(learner_id)


# --- feature flags (D56) ---


class FeatureOut(Out):
    key: str
    label: str
    description: str
    mode: str  # off | everyone | groups
    groups: list[uuid.UUID]  # who has it in "groups" mode

    @classmethod
    def of(cls, feature: FeatureView) -> FeatureOut:
        return cls(**asdict(feature))


class FeatureChange(BaseModel):
    mode: str = Field(max_length=10)
    group_ids: list[uuid.UUID] = Field(default=[], max_length=100)


@router.get("/features")
def features(admin: AdminDep) -> list[FeatureOut]:
    return [FeatureOut.of(f) for f in admin.features()]


@router.put("/features/{key}")
def set_feature(key: str, body: FeatureChange, admin: AdminDep) -> list[FeatureOut]:
    return [FeatureOut.of(f) for f in admin.set_feature(key, body.mode, body.group_ids)]


# --- groups (D55) ---


class GroupOut(Out):
    id: uuid.UUID
    name: str
    builtin: bool  # the Admin group: its members are the admins
    members: int

    @classmethod
    def of(cls, group: GroupView) -> GroupOut:
        return cls(**asdict(group))


class GroupName(BaseModel):
    name: str = Field(max_length=60)


@router.get("/groups")
def groups(admin: AdminDep) -> list[GroupOut]:
    return [GroupOut.of(g) for g in admin.groups()]


@router.post("/groups", status_code=201)
def create_group(body: GroupName, admin: AdminDep) -> list[GroupOut]:
    return [GroupOut.of(g) for g in admin.create_group(body.name)]


@router.put("/groups/{group_id}")
def rename_group(group_id: uuid.UUID, body: GroupName, admin: AdminDep) -> list[GroupOut]:
    return [GroupOut.of(g) for g in admin.rename_group(group_id, body.name)]


@router.delete("/groups/{group_id}")
def delete_group(group_id: uuid.UUID, admin: AdminDep) -> list[GroupOut]:
    return [GroupOut.of(g) for g in admin.delete_group(group_id)]


# --- engagement (D70) ---


class DayPointOut(Out):
    day: date
    partial: bool  # today, so far
    active: int
    weekly: int
    monthly: int
    stickiness: float | None
    new: int
    median_minutes: float | None
    low_minutes: float | None  # 5th percentile
    high_minutes: float | None  # 95th percentile


class WeekPointOut(Out):
    start: date
    partial: bool
    active: int
    new: int
    retained: int
    returning: int
    lost: int
    quick_ratio: float | None
    lessons_per_active: float | None
    activated: float | None


class CohortOut(Out):
    start: date
    size: int
    retention: list[float | None]  # at each of retention_weeks


class WeekdayOut(Out):
    name: str
    average_active: float | None
    median_minutes: float | None


class HeadlineOut(Out):
    daily_active: float
    daily_active_before: float
    weekly_active: int
    weekly_active_before: int
    monthly_active: int
    monthly_active_before: int
    stickiness: float | None
    median_minutes: float | None
    median_minutes_before: float | None
    quick_ratio: float | None


class ReleaseOut(Out):
    version: str
    day: date


class EngagementOut(Out):
    headline: HeadlineOut
    days: list[DayPointOut]
    weeks: list[WeekPointOut]
    cohorts: list[CohortOut]
    weekdays: list[WeekdayOut]
    releases: list[ReleaseOut]
    retention_weeks: list[int]
    time_zone: str


@router.get("/engagement")
def engagement(admin: AdminDep, days: Annotated[int, Query(ge=7, le=365)] = 90) -> EngagementOut:
    """How the app is used, in aggregate: never anyone's own activity (D70)."""
    report = admin.engagement(days, ZoneInfo(get_settings().analytics_time_zone))
    return EngagementOut.model_validate(
        {
            **asdict(report.figures),
            "releases": [asdict(r) for r in report.releases],
            "retention_weeks": list(RETENTION_WEEKS),
            "time_zone": report.time_zone,
        }
    )


# --- usage ---


class TallyOut(Out):
    key: str
    cost_usd: float
    calls: int


class UsageOut(Out):
    days: int
    cost_usd: float
    calls: int
    web_searches: int
    by_day: list[TallyOut]
    by_task: list[TallyOut]
    by_model: list[TallyOut]
    by_profile: list[TallyOut]
    top_learners: list[TallyOut]
    accounts: int
    anonymous_learners: int
    new_learners: int
    maps_created: int
    lessons_finished: int

    @classmethod
    def of(cls, usage: UsageSummary) -> UsageOut:
        return cls.model_validate(asdict(usage))


@router.get("/usage")
def usage(admin: AdminDep, days: Annotated[int, Query(ge=1, le=365)] = 7) -> UsageOut:
    return UsageOut.of(admin.usage(days))


# --- invites ---


class InviteOut(Out):
    email: str
    invited_at: datetime
    sent_at: datetime | None
    expires_at: datetime  # unused invites lapse (D50); used ones are deleted (D51)
    groups: list[uuid.UUID]  # joined when the invite is used (D55)
    invited_by: str | None  # who sent it, when not an admin's own dashboard (D56)
    send_failed: bool = False  # saved, but the mail server refused the email just now

    @classmethod
    def of(cls, invite: Invite) -> InviteOut:
        return cls.model_validate(asdict(invite))


class InviteRequest(BaseModel):
    email: str = Field(max_length=320)
    send: bool = True  # email them the invite


@router.get("/invites")
def invites(admin: AdminDep) -> list[InviteOut]:
    return [InviteOut.of(i) for i in admin.invites()]


@router.post("/invites", status_code=201)
def invite(body: InviteRequest, admin: AdminDep) -> InviteOut:
    return InviteOut.of(admin.invite(body.email, body.send))


@router.delete("/invites/{email}", status_code=204)
def revoke_invite(email: str, admin: AdminDep) -> None:
    admin.revoke_invite(email)


@router.put("/invites/{email}/groups")
def set_invite_groups(email: str, body: GroupsChange, admin: AdminDep) -> list[InviteOut]:
    """Groups the invited person joins when their invite is used (D55)."""
    return [InviteOut.of(i) for i in admin.set_invite_groups(email, body.group_ids)]


# --- feedback ---


class FeedbackNoteOut(Out):
    id: int
    created_at: datetime
    text: str
    page: str
    context_level: str
    resolved: bool
    learner_id: uuid.UUID | None  # only with full context (D29)
    learner_email: str | None
    context: dict

    @classmethod
    def of(cls, note: FeedbackNote) -> FeedbackNoteOut:
        return cls.model_validate(asdict(note))


class FeedbackSenderOut(Out):
    learner_id: uuid.UUID
    email: str | None
    notes: int

    @classmethod
    def of(cls, sender: FeedbackSender) -> FeedbackSenderOut:
        return cls.model_validate(asdict(sender))


class TimelineEventOut(Out):
    occurred_at: datetime
    kind: str
    summary: str
    duration_ms: int | None
    data: dict

    @classmethod
    def of(cls, event: TimelineEvent) -> TimelineEventOut:
        return cls.model_validate(asdict(event))


class ResolveRequest(BaseModel):
    resolved: bool = True


@router.get("/feedback")
def feedback(
    admin: AdminDep,
    include_resolved: bool = False,
    learner_id: uuid.UUID | None = None,
    anonymous_only: bool = False,
) -> list[FeedbackNoteOut]:
    notes = admin.feedback(include_resolved, learner_id, anonymous_only)
    return [FeedbackNoteOut.of(n) for n in notes]


class FeedbackExportOut(Out):
    filename: str
    markdown: str


@router.get("/feedback/export")
def export_feedback(
    request: Request,
    admin: AdminDep,
    clock: Annotated[Clock, Depends(get_clock)],
    level: ExportLevel = ExportLevel.SAFE,
    ids: Annotated[list[int], Query(max_length=MAX_FULL_NOTES)] = [],  # noqa: B006
    include_resolved: bool = False,
    learner_id: uuid.UUID | None = None,
    anonymous_only: bool = False,
) -> FeedbackExportOut:
    """Notes with their timelines as one Markdown file, to work through outside the dashboard
    (D47). Safe: the listed notes, with only what the app recorded. Full: the notes named by
    `ids`, with what learners and the model wrote (D49). Nothing changes here."""
    now = clock()
    if level is ExportLevel.FULL:
        notes = admin.export_notes(ids)
        filters = f"the {len(ids)} note{'s' if len(ids) != 1 else ''} asked for"
    else:
        notes = admin.export_feedback(include_resolved, learner_id, anonymous_only)
        filters = ", ".join(
            [
                "open and resolved" if include_resolved else "open only",
                *(["from one account"] if learner_id else []),
                *(["notes without an account"] if anonymous_only else []),
            ]
        )
    markdown = feedback_markdown(
        get_settings().app_name, level, notes, filters, now, route_finder(request.app)
    )
    return FeedbackExportOut(
        filename=f"feedback-{level.value}-{now:%Y%m%d-%H%M}.md", markdown=markdown
    )


def route_finder(app: FastAPI) -> Callable[[str], str | None]:
    """An API path's route template (`/api/lessons/{lesson_id}/reply`), if it's one of ours.
    From the OpenAPI document: FastAPI's own route list nests included routers in private
    wrappers."""
    patterns = [(compile_path(path)[0], path) for path in app.openapi()["paths"]]

    def route_of(path: str) -> str | None:
        return next((template for regex, template in patterns if regex.match(path)), None)

    return route_of


class ResolveManyRequest(BaseModel):
    ids: list[int] = Field(min_length=1, max_length=500)
    resolved: bool = True


class ResolveManyOut(Out):
    ids: list[int]  # the ones that were notes


@router.post("/feedback/resolved")
def resolve_many(body: ResolveManyRequest, admin: AdminDep) -> ResolveManyOut:
    """Resolve (or reopen) many notes at once, e.g. the ids Claude listed (D49)."""
    return ResolveManyOut(ids=admin.resolve_many(body.ids, body.resolved))


@router.get("/feedback/senders")
def feedback_senders(admin: AdminDep) -> list[FeedbackSenderOut]:
    return [FeedbackSenderOut.of(s) for s in admin.feedback_senders()]


@router.get("/feedback/{note_id}/timeline")
def feedback_timeline(note_id: int, admin: AdminDep) -> list[TimelineEventOut]:
    return [TimelineEventOut.of(e) for e in admin.timeline(note_id)]


@router.put("/feedback/{note_id}/resolved")
def resolve_feedback(note_id: int, body: ResolveRequest, admin: AdminDep) -> FeedbackNoteOut:
    return FeedbackNoteOut.of(admin.resolve(note_id, body.resolved))
