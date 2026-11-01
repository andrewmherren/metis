"""The learner's account: who they are, sign-in, and account-wide settings (TECH_SPEC D27)."""

import logging
import uuid
from collections.abc import Iterable
from dataclasses import replace
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.accounts import Principal, SecurityKind, Unauthorized, cookie_name, record_security
from app.accounts.dev_options import MAP_VIEWS
from app.accounts.directory import AccountDirectory
from app.accounts.export import personal_data
from app.accounts.features import Feature, FeatureOff, features_of, has
from app.accounts.invites import Invite, Invites, may_use
from app.accounts.removal import delete_account
from app.accounts.security import device_of
from app.accounts.two_step import TwoStep, TwoStepFailed, admin_refusal
from app.accounts.verification import EmailVerifications
from app.api import wording
from app.api.deps import (
    CurrentSettings,
    LearnersDep,
    PrincipalDep,
    PrincipalEvenIfLockedDep,
    bearer_token,
    get_clock,
    get_directory,
    get_invites,
    get_two_step,
    get_verifications,
)
from app.api.limits import client_address
from app.api.schemas import Out
from app.config import Settings, get_settings
from app.db import get_session
from app.domain import AuditLevel, LearnerKind, ThemeChoice
from app.errors import ErrorCode
from app.learning import Clock, InvalidInput
from app.learning.repository import Repository
from app.legal.agreements import Agreements
from app.legal.documents import Document
from app.llm.profiles import PROFILES
from app.models import LearnerRow, SecurityEventRow

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api")
TwoStepDep = Annotated[TwoStep, Depends(get_two_step)]


class SettingsOut(Out):
    theme: ThemeChoice
    audit_level: AuditLevel  # off | standard ("anonymous": nothing you typed) | full


class DevOptionsOut(Out):
    """Dev settings (D57), for those the flag is on for."""

    map_view: str
    advisor_search: bool  # the course advisor may search the web (D59)
    model_profile: str | None  # their own; None: the default
    default_profile: str
    profiles: list[str]
    map_views: list[str]

    @classmethod
    def of(cls, principal: Principal, settings: Settings) -> DevOptionsOut:
        return cls(
            map_view=principal.dev_options.map_view,
            advisor_search=principal.dev_options.advisor_search,
            model_profile=principal.model_profile,
            default_profile=settings.model_profile,
            profiles=sorted(PROFILES),
            map_views=list(MAP_VIEWS),
        )


class DocumentRefOut(Out):
    kind: str
    title: str
    version: str


class MeOut(Out):
    kind: LearnerKind
    signed_in: bool
    saved: bool  # there's a learner to save settings for (a visitor has none until a map)
    email: str | None
    email_verified: bool  # proven (D38); invites and admin rights depend on it
    is_admin: bool
    invite_only: bool  # the app is invite only right now (D38)
    may_use: bool  # this learner may use it: always true unless invite only or locked
    locked: bool  # locked by an admin (D61)
    contact_email: (
        str | None
    )  # where to reach whoever runs the app (SUPPORT_EMAIL, else ADMIN_EMAIL)
    settings: SettingsOut
    maps: int  # how many maps they have
    max_maps: int  # their plan's limit
    features: list[Feature]  # the feature flags on for them (D56)
    dev_options: DevOptionsOut | None  # with the dev_settings flag (D57)
    # The terms and policies still to agree to before using the app (D67); for a visitor,
    # every one, agreed to with their first map.
    agreements_needed: list[DocumentRefOut]

    @classmethod
    def of(
        cls,
        principal: Principal,
        maps: int,
        settings: Settings,
        invited: bool = False,
        features: Iterable[Feature] = (),
        needed: Iterable[Document] = (),
    ) -> MeOut:
        account = principal.kind is LearnerKind.ACCOUNT
        return cls(
            kind=principal.kind,
            signed_in=account,
            saved=principal.learner_id is not None,
            email=principal.email,
            email_verified=principal.email_verified,
            is_admin=principal.is_admin,
            invite_only=settings.invite_only,
            may_use=may_use(principal, settings.invite_only, invited),
            locked=principal.locked,
            contact_email=settings.contact_email or None,
            settings=SettingsOut(
                theme=principal.settings.theme, audit_level=principal.settings.audit_level
            ),
            maps=maps,
            max_maps=settings.account_max_curricula
            if account
            else settings.anonymous_max_curricula,
            features=sorted(features),
            dev_options=DevOptionsOut.of(principal, settings)
            if Feature.DEV_SETTINGS in features
            else None,
            agreements_needed=[
                DocumentRefOut(kind=d.kind, title=d.title, version=d.version) for d in needed
            ],
        )


def _me(principal: Principal, session: Session, settings: Settings, invited: bool) -> MeOut:
    maps = _maps(session, principal)
    needed = Agreements(session, get_clock()).needed(principal.learner_id)
    # A locked account sees no features, so the screens for them don't show (D92).
    features = () if principal.locked else features_of(session, principal)
    return MeOut.of(principal, maps, settings, invited, features, needed)


class AccountSettingsRequest(BaseModel):
    theme: ThemeChoice | None = None
    audit_level: AuditLevel | None = None


SessionDep = Annotated[Session, Depends(get_session)]
InvitesDep = Annotated[Invites, Depends(get_invites)]


def _maps(session: Session, principal: Principal) -> int:
    if principal.learner_id is None:
        return 0
    return Repository(session, principal.learner_id).count_curricula()


# The routes a locked account may still use take PrincipalEvenIfLockedDep (D92): what
# state it's in, signing in to see that, its data and security log, and leaving.
@router.get("/me")
def me(
    principal: PrincipalEvenIfLockedDep,
    session: SessionDep,
    settings: CurrentSettings,
    invites: InvitesDep,
) -> MeOut:
    invited = invites.is_invited(principal.email)
    return _me(principal, session, settings, invited)


@router.put("/me/settings")
def update_settings(
    body: AccountSettingsRequest,
    principal: PrincipalDep,
    learners: LearnersDep,
    session: SessionDep,
    settings: CurrentSettings,
    invites: InvitesDep,
) -> MeOut:
    updated = learners.update_settings(principal, body.theme, body.audit_level)
    return _me(updated, session, settings, invites.is_invited(updated.email))


class VerifyEmailRequest(BaseModel):
    token: str = Field(max_length=200)


@router.post("/me/verify-email", status_code=202)
def send_verification(
    principal: PrincipalDep,
    verifications: Annotated[EmailVerifications, Depends(get_verifications)],
) -> None:
    """Email the signed-in learner a link that proves their email."""
    if principal.kind is not LearnerKind.ACCOUNT or principal.learner_id is None:
        raise Unauthorized(ErrorCode.SIGN_IN_FIRST)
    verifications.send(principal.learner_id)


@router.post("/verify-email", status_code=204)
def verify_email(
    body: VerifyEmailRequest,
    verifications: Annotated[EmailVerifications, Depends(get_verifications)],
) -> None:
    """The link from the email: the token is the proof, so no sign-in is needed."""
    verifications.confirm(body.token)


# --- invites from people with the invites feature (D56) ---


class MyInviteOut(Out):
    email: str
    invited_at: datetime
    sent_at: datetime | None
    expires_at: datetime
    send_failed: bool = False


class MyInviteRequest(BaseModel):
    email: str = Field(max_length=320)


def _inviter(principal: Principal, request: Request, session: Session) -> uuid.UUID:
    learner_id, _ = _signed_in(principal, request)
    if not has(session, principal, Feature.INVITES):
        raise FeatureOff(ErrorCode.FEATURE_OFF)
    return learner_id


@router.get("/me/invites")
def my_invites(
    request: Request, principal: PrincipalDep, session: SessionDep, invites: InvitesDep
) -> list[MyInviteOut]:
    learner_id = _inviter(principal, request, session)
    return [_my_invite(i) for i in invites.sent_by(learner_id)]


@router.post("/me/invites", status_code=201)
def invite_someone(
    body: MyInviteRequest,
    request: Request,
    principal: PrincipalDep,
    session: SessionDep,
    invites: InvitesDep,
) -> MyInviteOut:
    """Invite someone by email: they may then sign up while the app is invite only."""
    learner_id = _inviter(principal, request, session)
    return _my_invite(invites.add_for(body.email, learner_id, principal.email))


@router.delete("/me/invites/{email}", status_code=204)
def withdraw_invite(
    email: str, request: Request, principal: PrincipalDep, session: SessionDep, invites: InvitesDep
) -> None:
    learner_id = _inviter(principal, request, session)
    invites.revoke_own(email, learner_id)


def _my_invite(invite: Invite) -> MyInviteOut:
    return MyInviteOut(
        email=invite.email,
        invited_at=invite.invited_at,
        sent_at=invite.sent_at,
        expires_at=invite.expires_at,
        send_failed=invite.send_failed,
    )


# --- dev settings (D57) ---


class DevOptionsChange(BaseModel):
    map_view: str | None = Field(default=None, max_length=20)
    advisor_search: bool | None = None
    model_profile: str | None = Field(default=None, max_length=32)  # "default": none of their own


@router.put("/me/dev-options")
def change_dev_options(
    body: DevOptionsChange,
    request: Request,
    principal: PrincipalDep,
    session: SessionDep,
    settings: CurrentSettings,
) -> DevOptionsOut:
    learner_id, _ = _signed_in(principal, request)
    if not has(session, principal, Feature.DEV_SETTINGS):
        raise FeatureOff(ErrorCode.FEATURE_OFF)
    row = session.get(LearnerRow, learner_id)
    assert row is not None
    options = principal.dev_options
    if body.map_view is not None:
        if body.map_view not in MAP_VIEWS:
            raise InvalidInput(ErrorCode.UNKNOWN_OPTION, field="map_view")
        options = replace(options, map_view=body.map_view)
    if body.advisor_search is not None:
        options = replace(options, advisor_search=body.advisor_search)
    if body.model_profile is not None:
        if body.model_profile != "default" and body.model_profile not in PROFILES:
            raise InvalidInput(ErrorCode.UNKNOWN_OPTION, field="model_profile")
        row.model_profile = None if body.model_profile == "default" else body.model_profile
    row.dev_options = options.to_json()
    session.commit()
    updated = replace(principal, dev_options=options, model_profile=row.model_profile)
    return DevOptionsOut.of(updated, settings)


# --- your data (D52) ---


@router.get("/me/export")
def export_my_data(
    request: Request,
    principal: PrincipalEvenIfLockedDep,
    session: SessionDep,
    clock: Annotated[Clock, Depends(get_clock)],
) -> dict[str, Any]:
    """Everything the app holds about this account, to download (GDPR articles 15 and 20)."""
    learner_id, _ = _signed_in(principal, request)
    return personal_data(session, learner_id, clock())


# --- leaving: deleting your own account (D52) ---


class DeleteAccountRequest(BaseModel):
    email: str = Field(max_length=320)  # typed again, to confirm


@router.delete("/me", status_code=204)
def delete_my_account(
    body: DeleteAccountRequest,
    request: Request,
    principal: PrincipalEvenIfLockedDep,
    session: SessionDep,
    clock: Annotated[Clock, Depends(get_clock)],
    invites: InvitesDep,
    directory: Annotated[AccountDirectory, Depends(get_directory)],
) -> None:
    """Delete this account and everything that's theirs, as an admin would (D45): their
    sign-in account too, so nothing is left to sign back into."""
    learner_id, _ = _signed_in(principal, request)
    email = (principal.email or "").strip().lower()
    if not email or body.email.strip().lower() != email:
        raise InvalidInput(ErrorCode.CONFIRM_WITH_EMAIL)
    admin_email = (get_settings().admin_email or "").strip().lower()
    if admin_email and email == admin_email:
        raise InvalidInput(ErrorCode.MAIN_ADMIN_ACCOUNT)
    row = session.get(LearnerRow, learner_id)
    assert row is not None
    delete_account(session, directory, invites, row, learner_id, clock())


# --- the learner's own security log (D52) ---

SECURITY_LOG_SIZE = 50


class SecurityEntryOut(Out):
    occurred_at: datetime
    kind: str
    description: str


@router.get("/me/security")
def security_log(
    request: Request, principal: PrincipalEvenIfLockedDep, session: SessionDep
) -> list[SecurityEntryOut]:
    """The latest security events on this account: sign-ins and where from, changes to
    two-step and settings, and what admins did to it. So a learner can spot what wasn't them."""
    learner_id, _ = _signed_in(principal, request)
    rows = session.scalars(
        select(SecurityEventRow)
        .where(SecurityEventRow.learner_id == learner_id)
        .order_by(SecurityEventRow.occurred_at.desc(), SecurityEventRow.id.desc())
        .limit(SECURITY_LOG_SIZE)
    )
    return [
        SecurityEntryOut(
            occurred_at=row.occurred_at,
            kind=row.kind,
            description=wording.security_event(row.kind, row.details or {}),
        )
        for row in rows
    ]


# --- two-step sign-in (review S18) ---


class TwoStepOut(Out):
    available: bool  # the sign-in provider supports it here
    enrolled: bool  # set up through the app (D48)
    sign_in_again: bool = False  # this session signed in before it was set up


class TwoStepStartOut(Out):
    secret: str
    uri: str  # otpauth://


class TwoStepCode(BaseModel):
    code: str = Field(min_length=6, max_length=6, pattern=r"^[0-9]{6}$")


def _signed_in(principal: Principal, request: Request) -> tuple[uuid.UUID, str]:
    token = bearer_token(request)
    if principal.kind is not LearnerKind.ACCOUNT or principal.learner_id is None or not token:
        raise Unauthorized(ErrorCode.SIGN_IN_FIRST)
    return principal.learner_id, token


@router.get("/me/two-step")
def two_step_status(request: Request, principal: PrincipalDep, two_step: TwoStepDep) -> TwoStepOut:
    learner_id, token = _signed_in(principal, request)
    if not two_step.available:
        return TwoStepOut(available=False, enrolled=False)
    refusal = admin_refusal(
        two_step.enrolled(learner_id, token), principal.two_step_since, principal.signed_in_at
    )
    return TwoStepOut(
        available=True,
        enrolled=refusal is not ErrorCode.ADMIN_NEEDS_MFA,
        sign_in_again=refusal is ErrorCode.ADMIN_SIGN_IN_AGAIN,
    )


@router.post("/me/two-step")
def two_step_start(
    request: Request, principal: PrincipalDep, two_step: TwoStepDep
) -> TwoStepStartOut:
    """A new authenticator secret; nothing changes until a code from it is confirmed."""
    _, token = _signed_in(principal, request)
    enrollment = two_step.start(token, principal.email or "account", get_settings().app_name)
    return TwoStepStartOut(secret=enrollment.secret, uri=enrollment.uri)


@router.post("/me/two-step/confirm")
def two_step_confirm(
    body: TwoStepCode,
    request: Request,
    principal: PrincipalDep,
    two_step: TwoStepDep,
    session: SessionDep,
    clock: Annotated[Clock, Depends(get_clock)],
) -> TwoStepOut:
    """Turn two-step on, then end every session: those from before never used a code, so
    admin powers need a new sign-in with one (D48)."""
    learner_id, token = _signed_in(principal, request)
    two_step.confirm(learner_id, token, body.code)
    now = clock()
    row = session.get(LearnerRow, learner_id)
    assert row is not None
    row.two_step_enrolled_at = now
    record_security(session, SecurityKind.TWO_STEP_ENABLED, learner_id, now)
    session.commit()
    try:
        two_step.sign_out_everywhere(token)
    except TwoStepFailed:  # admin routes still refuse older sessions; this is belt and braces
        logger.warning("Couldn't sign out other sessions after two-step was set up")
    return TwoStepOut(available=True, enrolled=True, sign_in_again=True)


@router.post("/session")
def sign_in(
    request: Request,
    response: Response,
    principal: PrincipalEvenIfLockedDep,
    learners: LearnersDep,
    session: SessionDep,
    settings: CurrentSettings,
    invites: InvitesDep,
) -> MeOut:
    """Call once after signing in: the anonymous learner's maps move into the account."""
    secure = get_settings().cookie_secure
    name = cookie_name(secure)
    signed_in = learners.sign_in(
        principal,
        request.cookies.get(name),
        address=client_address(request),
        device=device_of(request.headers.get("user-agent")),
    )
    # The anonymous learner is now part of the account.
    response.delete_cookie(name, secure=secure, httponly=True, samesite="lax")
    invited = invites.is_invited(signed_in.email)
    return _me(signed_in, session, settings, invited)
