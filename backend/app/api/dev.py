"""Development support: client config and dev notes (TECH_SPEC D20)."""

import uuid
from dataclasses import asdict
from typing import Any

from fastapi import APIRouter, status
from pydantic import BaseModel

from app import audit
from app.accounts import public_auth_config
from app.api.deps import CurriculaDep
from app.api.schemas import Out
from app.config import get_settings
from app.domain import AuthProviderName
from app.learning import InvalidInput, NotFound

router = APIRouter(prefix="/api")


class AuthConfigOut(Out):
    """How the browser signs in: OIDC discovery from `authority`, with a public PKCE client."""

    provider: AuthProviderName
    authority: str
    client_id: str


class ClientConfig(Out):
    dev_notes_enabled: bool
    auth: AuthConfigOut | None  # None: accounts are off; everyone is anonymous


class DevNoteRequest(BaseModel):
    text: str
    page: str
    curriculum_id: uuid.UUID | None = None
    lesson_id: uuid.UUID | None = None
    client: dict[str, Any] = {}  # what the UI was showing (phase, last action, ...)


@router.get("/config")
def client_config() -> ClientConfig:
    settings = get_settings()
    auth = public_auth_config(settings)
    return ClientConfig(
        dev_notes_enabled=settings.dev_notes_enabled,
        auth=AuthConfigOut(**asdict(auth)) if auth else None,
    )


@router.post("/dev-notes", status_code=status.HTTP_201_CREATED)
def add_dev_note(body: DevNoteRequest, curricula: CurriculaDep) -> dict[str, bool]:
    """Drew's note about odd behavior, saved with a snapshot of what was happening."""
    if not get_settings().dev_notes_enabled:
        raise NotFound("Dev notes are disabled")
    text = body.text.strip()
    if not text:
        raise InvalidInput("Note must not be empty")

    snapshot = None
    if body.curriculum_id is not None:
        try:
            snapshot = curricula.snapshot(body.curriculum_id)
        except NotFound:
            snapshot = {"error": "curriculum not found"}
    audit.record(
        audit.Kind.DEV_NOTE,
        text.splitlines()[0][:120],
        curriculum_id=body.curriculum_id,
        lesson_id=body.lesson_id,
        data={"text": text, "page": body.page, "client": body.client, "snapshot": snapshot},
        always=True,
    )
    return {"recorded": True}
