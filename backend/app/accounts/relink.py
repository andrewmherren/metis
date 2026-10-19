"""Move an account's history to its new sign-in user, after the user pool is rebuilt.

The app finds an account by its sign-in provider's (issuer, subject) only (TECH_SPEC D27).
A new Cognito user pool means a new issuer and new subjects, so the first sign-in after a
rebuild creates a fresh, empty account beside the old one. This points the old account at
the new user and removes the fresh one, so maps, settings and admin powers carry over.

Run it in the api container, after signing in once to the new pool and before making
anything there:

    python -m app.accounts.relink you@example.com           # shows what it would do
    python -m app.accounts.relink you@example.com --apply   # does it

Two-step is cleared: the authenticator went with the old pool, so set it up again (D48).
"""

import argparse
import sys
from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.accounts.groups import ADMIN_GROUP, groups_of
from app.accounts.security import SecurityKind, record_security
from app.config import get_settings
from app.db import session_factory
from app.domain import LearnerKind
from app.models import CurriculumRow, LearnerRow


class CannotRelink(Exception):
    """Not exactly one old account and one fresh, empty one for this email."""


@dataclass(frozen=True, slots=True)
class Relink:
    old: LearnerRow  # the account with the history, under the old issuer
    fresh: LearnerRow  # the empty one the first sign-in to the new pool made
    maps: int  # the old account's


def plan(session: Session, email: str, issuer: str) -> Relink:
    accounts = list(
        session.scalars(
            select(LearnerRow).where(
                LearnerRow.kind == LearnerKind.ACCOUNT.value,
                func.lower(LearnerRow.email) == email.strip().lower(),
            )
        )
    )
    fresh = [a for a in accounts if a.oidc_issuer == issuer]
    old = [a for a in accounts if a.oidc_issuer != issuer]
    if len(fresh) != 1:
        raise CannotRelink(
            f"{len(fresh)} accounts for this email under the current issuer; sign in to the "
            "new pool once first"
        )
    if len(old) != 1:
        raise CannotRelink(f"{len(old)} accounts for this email under other issuers")
    if _maps(session, fresh[0]):
        raise CannotRelink("the new account already has maps; relinking would lose them")
    return Relink(old[0], fresh[0], _maps(session, old[0]))


def apply(session: Session, relink: Relink, now: datetime) -> None:
    old, fresh = relink.old, relink.fresh
    issuer, subject = fresh.oidc_issuer, fresh.oidc_subject
    email, verified = fresh.email, fresh.email_verified
    previous = old.oidc_issuer
    session.delete(fresh)
    session.flush()  # free (issuer, subject) before the old account takes it
    old.oidc_issuer, old.oidc_subject = issuer, subject
    old.email, old.email_verified = email, verified
    old.two_step_enrolled_at = None  # the authenticator was in the old pool
    record_security(
        session, SecurityKind.ACCOUNT_RELINKED, old.id, now, from_issuer=previous, to_issuer=issuer
    )
    session.commit()


def main(
    argv: list[str] | None = None,
    sessions: Callable[[], AbstractContextManager[Session]] | None = None,
    issuer: str | None = None,
) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.accounts.relink")
    parser.add_argument("email")
    parser.add_argument("--apply", action="store_true", help="make the change")
    args = parser.parse_args(argv)
    issuer = issuer or get_settings().oidc_issuer
    with (sessions or session_factory())() as session:
        try:
            relink = plan(session, args.email, issuer)
        except CannotRelink as exc:
            print(f"Not relinked: {exc}.")
            return 1
        print(
            f"Account {relink.old.id} ({relink.maps} maps, admin: "
            f"{ADMIN_GROUP in groups_of(session, relink.old.id)}) "
            f"moves to the new sign-in user; empty account {relink.fresh.id} is removed."
        )
        if not args.apply:
            print("Nothing changed. Run again with --apply.")
            return 0
        apply(session, relink, datetime.now(UTC))
        print("Done. Sign out and back in, then set up two-step again.")
    return 0


def _maps(session: Session, learner: LearnerRow) -> int:
    count = select(func.count()).where(CurriculumRow.owner_id == learner.id)
    return session.scalar(count) or 0


if __name__ == "__main__":
    sys.exit(main())
