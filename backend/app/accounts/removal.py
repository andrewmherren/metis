"""Deleting an account and everything that's its own: by an admin (TECH_SPEC D45) or by the
learner themselves (D52). One way, so both remove the same things:

- their sign-in account at the provider (signed out everywhere, then deleted), so they can't
  simply sign back in;
- their learner row, and with it (by cascade) their maps, progress and email links;
- anonymous learners merged into the account, which are empty by now;
- any open invite for their email (D51);
- feedback notes they sent and their activity log, which have no foreign key to cascade
  (GDPR gap assessment G5);
- their email in the security log: the events stay (who did what, by id), the address
  doesn't.

The security event names the learner by id only, and who did it.
"""

import uuid
from datetime import datetime

from sqlalchemy import cast, delete, func, select, update
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Session

from app.accounts.directory import AccountDirectory
from app.accounts.invites import Invites
from app.accounts.security import SecurityKind, record_security
from app.audit.retention import forget_activity
from app.models import FeedbackRow, LearnerRow, SecurityEventRow

# Stands in for a deleted account's email in the security log.
FORGOTTEN_EMAIL = "(deleted account)"


def delete_account(
    session: Session,
    directory: AccountDirectory,
    invites: Invites,
    row: LearnerRow,
    by: uuid.UUID | None,
    now: datetime,
) -> None:
    removed = directory.remove(row.oidc_subject) if row.oidc_subject else False
    learner_id, email, kind = row.id, row.email, row.kind
    merged = session.scalars(select(LearnerRow.id).where(LearnerRow.merged_into == learner_id))
    ids = [learner_id, *merged]
    session.execute(delete(LearnerRow).where(LearnerRow.merged_into == learner_id))
    session.delete(row)
    session.execute(delete(FeedbackRow).where(FeedbackRow.learner_id.in_(ids)))
    forget_activity(session, ids)
    if email:
        invites.revoke(email, by)
        forget_email(session, email)
    record_security(
        session,
        SecurityKind.ACCOUNT_DELETED,
        None,
        now,
        learner=str(learner_id),
        learner_kind=kind,
        sign_in_account_removed=removed,
        by="themselves" if by == learner_id else str(by),
    )
    session.commit()


def forget_email(session: Session, email: str) -> None:
    """Blank an address in the security log (invites and account creation record it)."""
    session.execute(
        update(SecurityEventRow)
        .where(func.lower(SecurityEventRow.details["email"].astext) == email.lower())
        .values(details=SecurityEventRow.details.op("||")(cast({"email": FORGOTTEN_EMAIL}, JSONB)))
    )
