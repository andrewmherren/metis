"""The terms, privacy policy and related documents, and agreeing to them (TECH_SPEC D67)."""

from dataclasses import asdict
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from app.accounts import Principal, Unauthorized
from app.api.deps import AgreementsDep, PrincipalEvenIfLockedDep, get_agreeing_learner
from app.api.schemas import Out
from app.config import get_settings
from app.errors import ErrorCode
from app.learning.errors import NotFound
from app.legal.documents import document, documents

router = APIRouter(prefix="/api")


class DocumentOut(Out):
    kind: str
    title: str
    version: str  # the date of the text as it stands
    agree_from: str  # agreeing to this version or later still counts
    requires_agreement: bool  # otherwise part of one that is, by reference
    text: str  # Markdown


class DocumentSummaryOut(Out):
    kind: str
    title: str
    version: str
    requires_agreement: bool


class AgreeRequest(BaseModel):
    """Each document agreed to, at the version the learner was shown."""

    versions: dict[str, str] = Field(max_length=10)


class AgreedOut(Out):
    document: str
    version: str
    agreed_at: datetime
    context: str  # "first_use" or "update"


@router.get("/legal")
def list_documents() -> list[DocumentSummaryOut]:
    """Every document in force, for the footer and the account menu's page. Anyone may read."""
    return [
        DocumentSummaryOut(
            kind=d.kind, title=d.title, version=d.version, requires_agreement=d.requires_agreement
        )
        for d in documents()
        if d.active
    ]


@router.get("/legal/{kind}")
def read_document(kind: str) -> DocumentOut:
    doc = document(kind)
    if doc is None or not doc.active:
        raise NotFound(ErrorCode.DOCUMENT_NOT_FOUND)
    return DocumentOut(
        kind=doc.kind,
        title=doc.title,
        version=doc.version,
        agree_from=doc.agree_from,
        requires_agreement=doc.requires_agreement,
        text=doc.rendered(get_settings()),
    )


@router.post("/agreements")
def agree(
    body: AgreeRequest,
    learner: Annotated[Principal, Depends(get_agreeing_learner)],
    agreements: AgreementsDep,
) -> list[AgreedOut]:
    """Agree to documents at the versions shown. A visitor becomes an anonymous learner to
    record it (their first map comes next). Refused if one changed meanwhile."""
    assert learner.learner_id is not None
    return [AgreedOut(**asdict(a)) for a in agreements.agree(learner.learner_id, body.versions)]


@router.get("/me/agreements")
def my_agreements(
    principal: PrincipalEvenIfLockedDep, agreements: AgreementsDep
) -> list[AgreedOut]:
    """What this learner agreed to and when, newest first. Open without the gate, so someone
    who hasn't agreed to an update can still see what they agreed to before."""
    if principal.learner_id is None:
        raise Unauthorized(ErrorCode.NOTHING_TO_SAVE)
    return [AgreedOut(**asdict(a)) for a in agreements.history(principal.learner_id)]
