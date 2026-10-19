"""Deleting an account and everything that's its own: by an admin (TECH_SPEC D45) or by the
learner themselves (D52). One way, so both remove the same things:

- their sign-in account at the provider (signed out everywhere, then deleted), so they can't
  simply sign back in;
- their learner row, and with it (by cascade) their maps, progress and email links;
- anonymous learners merged into the account, which are empty by now;
- any open invite for their email (D51).

The security event names the learner by id only, and who did it.
"""

import uuid
from datetime import datetime

from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.accounts.directory import AccountDirectory
from app.accounts.invites import Invites
from app.accounts.security import SecurityKind, record_security
from app.models import LearnerRow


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
    session.execute(delete(LearnerRow).where(LearnerRow.merged_into == learner_id))
    session.delete(row)
    if email:
        invites.revoke(email, by)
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
