"""Who has agreed to which documents, and the gate that holds the app until they have
(TECH_SPEC D67).

Until someone has agreed to the current version of every document that applies to them, the
app refuses everything that uses it (`agreement_needed`), as for a locked account (D61).
Reading the documents, agreeing, downloading their data, deleting their account and signing
out still work. A visitor agrees before their first map, which is when the app first keeps
anything of theirs.
"""

import uuid
from collections.abc import Collection, Iterable
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import ColumnElement, and_, exists, false, func, or_, select
from sqlalchemy.orm import Session

from app.accounts.learners import Principal
from app.errors import AppError, ErrorCode
from app.learning.base import Clock
from app.legal.documents import Document, document, to_agree
from app.models import AgreementRow, LearnerRow


class AgreementNeeded(AppError):
    """Documents to agree to before using the app (403)."""


class StaleVersion(AppError):
    """Agreeing to a version that's no longer current (409): read the new one."""


@dataclass(frozen=True, slots=True)
class Agreed:
    document: str
    version: str
    agreed_at: datetime
    context: str


@dataclass(frozen=True, slots=True)
class Standing:
    """Where a set of learners stands on one document (the admin's Users tab)."""

    kind: str
    title: str
    version: str  # the current one
    current: int  # agreed to a version that still counts
    behind: int  # agreed only to versions that no longer count
    never: int


class Agreements:
    def __init__(self, session: Session, clock: Clock) -> None:
        self._session, self._clock = session, clock

    def needed(self, learner_id: uuid.UUID | None) -> list[Document]:
        """The documents still to agree to; all of them for a visitor."""
        latest = self._latest(learner_id) if learner_id else {}
        return [d for d in to_agree() if not (d.kind in latest and d.accepts(latest[d.kind]))]

    def check(self, principal: Principal) -> None:
        """Refuses the app to anyone who hasn't agreed to every current document."""
        if self.needed(principal.learner_id):
            raise AgreementNeeded(ErrorCode.AGREEMENT_NEEDED)

    def agree(self, learner_id: uuid.UUID, versions: dict[str, str]) -> list[Agreed]:
        """Record agreeing to these documents, each at the version the learner was shown."""
        latest, now, added = self._latest(learner_id), self._clock(), []
        for kind, version in versions.items():
            doc = document(kind)
            if doc is None or not doc.active or not doc.requires_agreement:
                raise StaleVersion(ErrorCode.AGREEMENT_OUT_OF_DATE)
            if version != doc.version:
                raise StaleVersion(ErrorCode.AGREEMENT_OUT_OF_DATE)
            context = "update" if kind in latest else "first_use"
            row = AgreementRow(
                learner_id=learner_id,
                document=kind,
                version=version,
                digest=doc.digest,
                agreed_at=now,
                context=context,
            )
            self._session.add(row)
            added.append(Agreed(kind, version, now, context))
        self._session.commit()
        return added

    def history(self, learner_id: uuid.UUID) -> list[Agreed]:
        """Everything they agreed to, newest first."""
        rows = self._session.scalars(
            select(AgreementRow)
            .where(AgreementRow.learner_id == learner_id)
            .order_by(AgreementRow.agreed_at.desc(), AgreementRow.id.desc())
        )
        return [Agreed(r.document, r.version, r.agreed_at, r.context) for r in rows]

    def latest_of(self, learner_ids: Collection[uuid.UUID]) -> dict[uuid.UUID, dict[str, str]]:
        """For each learner, the newest version they agreed to of each document."""
        latest: dict[uuid.UUID, dict[str, str]] = {}
        if not learner_ids:
            return latest
        rows = self._session.execute(
            select(AgreementRow.learner_id, AgreementRow.document, func.max(AgreementRow.version))
            .where(AgreementRow.learner_id.in_(learner_ids))
            .group_by(AgreementRow.learner_id, AgreementRow.document)
        )
        for learner, kind, version in rows:
            latest.setdefault(learner, {})[kind] = version
        return latest

    def standing(self, among: Collection[ColumnElement[bool]]) -> list[Standing]:
        """How many of the learners matching `among` have agreed to each current document."""
        total = self._session.scalar(select(func.count(LearnerRow.id)).where(*among)) or 0
        out = []
        for doc in to_agree():
            counted = self._session.execute(
                select(
                    func.count(func.distinct(AgreementRow.learner_id)),
                    func.count(func.distinct(AgreementRow.learner_id)).filter(
                        AgreementRow.version >= doc.agree_from
                    ),
                )
                .join(LearnerRow, LearnerRow.id == AgreementRow.learner_id)
                .where(AgreementRow.document == doc.kind, *among)
            ).one()
            ever, current = counted
            out.append(
                Standing(doc.kind, doc.title, doc.version, current, ever - current, total - ever)
            )
        return out

    def _latest(self, learner_id: uuid.UUID) -> dict[str, str]:
        """The newest version agreed to, per document."""
        latest: dict[str, str] = {}
        for kind, version in self._session.execute(
            select(AgreementRow.document, AgreementRow.version).where(
                AgreementRow.learner_id == learner_id
            )
        ):
            latest[kind] = max(version, latest.get(kind, ""))
        return latest


def kinds(docs: Iterable[Document]) -> list[str]:
    return [d.kind for d in docs]


def needs_agreeing() -> ColumnElement[bool]:
    """A condition on LearnerRow: some current document isn't agreed to yet."""
    missing = [
        ~exists().where(
            and_(
                AgreementRow.learner_id == LearnerRow.id,
                AgreementRow.document == doc.kind,
                AgreementRow.version >= doc.agree_from,
            )
        )
        for doc in to_agree()
    ]
    return or_(*missing) if missing else false()
