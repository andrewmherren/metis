"""Operator commands for accounts (review S9, S12).

docker compose exec backend python -m app.accounts.admin find you@example.com
docker compose exec backend python -m app.accounts.admin claim-orphans <learner id>
docker compose exec backend python -m app.accounts.admin security --days 7

Privileged actions take a learner id, never an email: emails come from the sign-in
provider and aren't verified locally, so anyone could sign up with yours. `find` shows the
ids behind an email, with when each account was created, so you can tell which is really
yours before acting.
"""

import argparse
import sys
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select

from app.accounts.learners import Learners
from app.db import session_factory
from app.models import CurriculumRow, LearnerRow, SecurityEventRow


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m app.accounts.admin")
    sub = parser.add_subparsers(dest="command", required=True)
    find = sub.add_parser("find", help="learner ids for an email (accounts only)")
    find.add_argument("email")
    claim = sub.add_parser("claim-orphans", help="give maps with no owner to an account")
    claim.add_argument("learner_id", type=uuid.UUID)
    log = sub.add_parser("security", help="the security log")
    log.add_argument("--days", type=int, default=7)
    log.add_argument("--kind", help="e.g. token_rejected, limit_reached, signed_in")
    args = parser.parse_args(argv)

    with session_factory()() as session:
        if args.command == "find":
            rows = session.scalars(
                select(LearnerRow).where(func.lower(LearnerRow.email) == args.email.lower())
            ).all()
            for row in rows:
                print(f"{row.id}  {row.kind}  created {row.created_at:%Y-%m-%d %H:%M}")
            if not rows:
                print("No learners with that email.")
        elif args.command == "claim-orphans":
            row = session.get(LearnerRow, args.learner_id)
            if row is None or row.kind != "account":
                sys.exit("No account with that id (anonymous learners can't claim maps).")
            orphans = session.scalar(select(func.count()).where(CurriculumRow.owner_id.is_(None)))
            if not orphans:
                print("No maps without an owner.")
                return
            claimed = Learners(session, lambda: datetime.now(UTC), None).claim_orphans(row.id)
            print(f"Gave {claimed} map(s) to {row.email or row.id}.")
        else:
            since = datetime.now(UTC) - timedelta(days=args.days)
            query = select(SecurityEventRow).where(SecurityEventRow.occurred_at >= since)
            if args.kind:
                query = query.where(SecurityEventRow.kind == args.kind)
            events = session.scalars(query.order_by(SecurityEventRow.occurred_at)).all()
            for event in events:
                when = f"{event.occurred_at:%Y-%m-%d %H:%M:%S}"
                print(f"{when}  {event.kind:<18} {event.learner_id or '-'}  {event.details}")
            print(f"{len(events)} event(s) in the last {args.days} day(s).")


if __name__ == "__main__":
    main()
