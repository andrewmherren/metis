"""The learner's account: who they are, sign-in, and account-wide settings (TECH_SPEC D27)."""

from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.accounts import COOKIE, Principal, Unauthorized
from app.accounts.invites import Invites, may_use
from app.accounts.verification import EmailVerifications
from app.api.deps import (
    CurrentSettings,
    LearnersDep,
    PrincipalDep,
    get_invites,
    get_verifications,
)
from app.api.schemas import Out
from app.config import Settings
from app.db import get_session
from app.domain import AuditLevel, LearnerKind, ThemeChoice
from app.errors import ErrorCode
from app.learning.repository import Repository

router = APIRouter(prefix="/api")


class SettingsOut(Out):
    theme: ThemeChoice
    audit_level: AuditLevel  # off | standard ("anonymous": nothing you typed) | full


class MeOut(Out):
    kind: LearnerKind
    signed_in: bool
    saved: bool  # there's a learner to save settings for (a visitor has none until a map)
    email: str | None
    email_verified: bool  # proven (D38); invites and admin rights depend on it
    is_admin: bool
    invite_only: bool  # the app is invite only right now (D38)
    may_use: bool  # this learner may use it: always true unless invite only
    settings: SettingsOut
    maps: int  # how many maps they have
    max_maps: int  # their plan's limit

    @classmethod
    def of(
        cls, principal: Principal, maps: int, settings: Settings, invited: bool = False
    ) -> "MeOut":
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
            settings=SettingsOut(
                theme=principal.settings.theme, audit_level=principal.settings.audit_level
            ),
            maps=maps,
            max_maps=settings.account_max_curricula
            if account
            else settings.anonymous_max_curricula,
        )


class AccountSettingsRequest(BaseModel):
    theme: ThemeChoice | None = None
    audit_level: AuditLevel | None = None


SessionDep = Annotated[Session, Depends(get_session)]
InvitesDep = Annotated[Invites, Depends(get_invites)]


def _maps(session: Session, principal: Principal) -> int:
    if principal.learner_id is None:
        return 0
    return Repository(session, principal.learner_id).count_curricula()


@router.get("/me")
def me(
    principal: PrincipalDep, session: SessionDep, settings: CurrentSettings, invites: InvitesDep
) -> MeOut:
    invited = invites.is_invited(principal.email)
    return MeOut.of(principal, _maps(session, principal), settings, invited)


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
    return MeOut.of(updated, _maps(session, updated), settings, invites.is_invited(updated.email))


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


@router.post("/session")
def sign_in(
    request: Request,
    response: Response,
    principal: PrincipalDep,
    learners: LearnersDep,
    session: SessionDep,
    settings: CurrentSettings,
    invites: InvitesDep,
) -> MeOut:
    """Call once after signing in: the anonymous learner's maps move into the account."""
    signed_in = learners.sign_in(principal, request.cookies.get(COOKIE))
    response.delete_cookie(COOKIE)  # the anonymous learner is now part of the account
    invited = invites.is_invited(signed_in.email)
    return MeOut.of(signed_in, _maps(session, signed_in), settings, invited)
