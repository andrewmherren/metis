"""What the browser needs to know: how to sign in, and the feedback endpoint (TECH_SPEC D29)."""

import uuid
from dataclasses import asdict
from typing import Any

from fastapi import APIRouter, status
from pydantic import BaseModel

from app.accounts import public_auth_config
from app.api.deps import FeedbackDep
from app.api.schemas import Out
from app.config import get_settings
from app.domain import AuthProviderName, FeedbackContext

router = APIRouter(prefix="/api")


class AuthConfigOut(Out):
    """How the browser signs in: OIDC discovery from `authority`, with a public PKCE client."""

    provider: AuthProviderName
    authority: str
    client_id: str


class ClientConfig(Out):
    auth: AuthConfigOut | None  # None: accounts are off; everyone is anonymous


class FeedbackRequest(BaseModel):
    text: str
    page: str
    context_level: FeedbackContext = FeedbackContext.ANONYMOUS
    curriculum_id: uuid.UUID | None = None
    lesson_id: uuid.UUID | None = None
    client: dict[str, Any] = {}  # what the UI was showing (phase, last action, ...)


class FeedbackOut(Out):
    id: int


@router.get("/config")
def client_config() -> ClientConfig:
    auth = public_auth_config(get_settings())
    return ClientConfig(auth=AuthConfigOut(**asdict(auth)) if auth else None)


@router.post("/feedback", status_code=status.HTTP_201_CREATED)
def add_feedback(body: FeedbackRequest, feedback: FeedbackDep) -> FeedbackOut:
    """A learner's note about what went well or could be better, with the context they chose."""
    note_id = feedback.submit(
        body.text,
        body.page,
        body.context_level,
        body.curriculum_id,
        body.lesson_id,
        body.client,
    )
    return FeedbackOut(id=note_id)
