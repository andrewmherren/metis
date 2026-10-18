"""The learner's account: who they are, sign-in, and account-wide settings (TECH_SPEC D27)."""

from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.accounts import COOKIE, Principal
from app.api.deps import LearnersDep, PrincipalDep
from app.api.schemas import Out
from app.config import get_settings
from app.db import get_session
from app.domain import AuditLevel, LearnerKind, ThemeChoice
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
    settings: SettingsOut
    maps: int  # how many maps they have
    max_maps: int  # their plan's limit

    @classmethod
    def of(cls, principal: Principal, maps: int) -> "MeOut":
        settings = get_settings()
        account = principal.kind is LearnerKind.ACCOUNT
        return cls(
            kind=principal.kind,
            signed_in=account,
            saved=principal.learner_id is not None,
            email=principal.email,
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


def _maps(session: Session, principal: Principal) -> int:
    if principal.learner_id is None:
        return 0
    return Repository(session, principal.learner_id).count_curricula()


@router.get("/me")
def me(principal: PrincipalDep, session: SessionDep) -> MeOut:
    return MeOut.of(principal, _maps(session, principal))


@router.put("/me/settings")
def update_settings(
    body: AccountSettingsRequest,
    principal: PrincipalDep,
    learners: LearnersDep,
    session: SessionDep,
) -> MeOut:
    updated = learners.update_settings(principal, body.theme, body.audit_level)
    return MeOut.of(updated, _maps(session, updated))


@router.post("/session")
def sign_in(
    request: Request,
    response: Response,
    principal: PrincipalDep,
    learners: LearnersDep,
    session: SessionDep,
) -> MeOut:
    """Call once after signing in: the anonymous learner's maps move into the account."""
    signed_in = learners.sign_in(principal, request.cookies.get(COOKIE))
    response.delete_cookie(COOKIE)  # the anonymous learner is now part of the account
    return MeOut.of(signed_in, _maps(session, signed_in))
