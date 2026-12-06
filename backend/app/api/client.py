"""What the browser needs to know: how to sign in, the feedback endpoint (TECH_SPEC D29), and
where it reports its own errors (D87)."""

import logging
import uuid
from dataclasses import asdict
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Request, status
from pydantic import BaseModel, ConfigDict, Field

from app import audit
from app.accounts import IdentityProvider, Unauthorized, public_auth_config
from app.accounts.learners import Learners, cookie_name
from app.api import client_errors
from app.api.deps import (
    FeedbackDep,
    PersonalInfoDep,
    PrincipalDep,
    bearer_token,
    get_identity,
    get_learners,
    get_two_step,
)
from app.api.limits import client_address
from app.api.schemas import Checked, Out
from app.audit.context import set_ids
from app.config import get_settings
from app.domain import AuthProviderName, FeedbackContext, LearnerKind
from app.errors import ErrorCode
from app.privacy.guard import Where
from app.privacy.scanners import Kind

router = APIRouter(prefix="/api")
logger = logging.getLogger(__name__)
_REPORTS = client_errors.ReportLimit()


class AuthConfigOut(Out):
    """How the browser signs in: OIDC discovery from `authority`, with a public PKCE client."""

    provider: AuthProviderName
    authority: str
    client_id: str
    logout_url: str | None = None  # Cognito: its /logout, as discovery doesn't name one
    sign_in_url: str | None = None  # Cognito's pages at auth.<domain> (D46)
    two_step: bool = False  # learners can set up an authenticator app here (review S18)


class ClientConfig(Out):
    auth: AuthConfigOut | None  # None: accounts are off; everyone is anonymous


class ClientContext(BaseModel):
    """What the UI was showing when the note was sent (frontend src/devContext.ts)."""

    model_config = ConfigDict(extra="ignore")

    curriculumId: str | None = Field(default=None, max_length=36)  # noqa: N815 (the UI's names)
    lessonId: str | None = Field(default=None, max_length=36)  # noqa: N815
    phase: str | None = Field(default=None, max_length=100)
    lastAction: str | None = Field(default=None, max_length=300)  # noqa: N815
    viewport: str | None = Field(default=None, max_length=20)


class FeedbackRequest(Checked):
    text: str = Field(max_length=8000)
    page: str = Field(max_length=300)
    context_level: FeedbackContext = FeedbackContext.ANONYMOUS
    curriculum_id: uuid.UUID | None = None
    lesson_id: uuid.UUID | None = None
    client: ClientContext = ClientContext()


class FeedbackOut(Out):
    id: int


@router.get("/config")
def client_config() -> ClientConfig:
    auth = public_auth_config(get_settings())
    two_step = get_two_step().available
    return ClientConfig(auth=AuthConfigOut(**asdict(auth), two_step=two_step) if auth else None)


@router.post("/feedback", status_code=status.HTTP_201_CREATED)
def add_feedback(
    body: FeedbackRequest,
    feedback: FeedbackDep,
    principal: PrincipalDep,
    identity: Annotated[IdentityProvider | None, Depends(get_identity)],
    personal_info: PersonalInfoDep,
) -> FeedbackOut:
    """A learner's note about what went well or could be better, with the context they chose.

    Accounts only, whenever accounts exist (D40): notes from anyone at all invite spam, and
    an account lets us follow up. With sign-in off (local development, e2e) anyone may.
    """
    if identity is not None and principal.kind is not LearnerKind.ACCOUNT:
        raise Unauthorized(ErrorCode.SIGN_IN_FIRST)
    personal_info.check(body.text, field="text", where="feedback", decision=body.decision())
    note_id = feedback.submit(
        body.text,
        body.page,
        body.context_level,
        body.curriculum_id,
        body.lesson_id,
        body.client.model_dump(exclude_none=True),
    )
    return FeedbackOut(id=note_id)


class NotSentRequest(BaseModel):
    where: Where
    kinds: list[Kind] = Field(max_length=len(Kind))


@router.post("/personal-info/not-sent", status_code=status.HTTP_204_NO_CONTENT)
def personal_info_not_sent(body: NotSentRequest, personal_info: PersonalInfoDep) -> None:
    """The learner was asked about personal information and cancelled (D62): recorded, with
    what was found, in their security log. The other answers come with the resent text."""
    personal_info.cancelled(body.where, body.kinds)


class ClientErrorReport(BaseModel):
    """What broke in the browser (frontend src/lib/errorReport.ts). Never what was typed."""

    model_config = ConfigDict(extra="ignore")

    kind: Literal["error", "rejection", "render"]  # window error, unhandled promise, React
    message: str = Field(max_length=client_errors.MESSAGE_CHARS)
    stack: str = Field(default="", max_length=client_errors.STACK_CHARS)
    page: str = Field(max_length=2000)
    build: str = Field(default="dev", max_length=40)


@router.post("/client-errors", status_code=status.HTTP_204_NO_CONTENT)
def report_client_error(
    body: ClientErrorReport,
    request: Request,
    learners: Annotated[Learners, Depends(get_learners)],
) -> None:
    """The web app broke in someone's browser (D87). It goes to the API log, which the
    client-errors alarm watches, and to the audit trail at the learner's own level (Off by
    default). Anyone may report, signed in or not, and a failed sign-in mustn't lose the
    report: who it was is looked up here, best effort. A few a minute per address; the rest
    are dropped."""
    if not _REPORTS.allow(client_address(request)):
        return
    page = client_errors.page_path(body.page)
    browser = client_errors.browser(request.headers.get("user-agent", ""))
    # Only values the browser can't use to forge another alarm's phrase: the message and
    # stack go to the audit trail alone, at the learner's own level.
    logger.warning(
        "Client error: %s on %s (build %s, %s)",
        body.kind,
        client_errors.log_safe(page),
        client_errors.log_safe(body.build),
        browser,
    )
    try:
        cookie = request.cookies.get(cookie_name(get_settings().cookie_secure))
        principal = learners.resolve(bearer_token(request), cookie)
        set_ids(level=principal.settings.audit_level, learner_id=principal.learner_id)
    except Exception:
        return  # in the log, not the trail
    audit.record(
        audit.Kind.ERROR,
        f"Browser error ({body.kind}) on {page}",
        data={"kind": body.kind, "page": page, "build": body.build, "browser": browser},
        sensitive={"message": body.message, "stack": client_errors.clean_stack(body.stack)},
    )
