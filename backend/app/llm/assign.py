"""Try a model profile on particular learners (TECH_SPEC D32; profiles in app/llm/profiles.py).

docker compose exec backend python -m app.llm.assign list                  # who has what
docker compose exec backend python -m app.accounts.admin find you@example.com  # your id
docker compose exec backend python -m app.llm.assign set <learner id> fast
docker compose exec backend python -m app.llm.assign set <learner id> default  # back to default

A learner's assignment wins over MODEL_PROFILE and MODEL_PROFILE_TRIAL. It takes effect on
their next request. It takes a learner id, not an email: emails aren't verified (review S12).
"""

import argparse
import sys
import uuid

from sqlalchemy import select

from app.config import get_settings
from app.db import session_factory
from app.llm.profiles import PROFILES
from app.models import LearnerRow

DEFAULT = "default"  # clears the assignment


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m app.llm.assign")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("list", help="learners with an assigned profile, and the defaults")
    assign = sub.add_parser("set", help="assign a learner a profile")
    assign.add_argument("learner_id", type=uuid.UUID, help="from app.accounts.admin find")
    assign.add_argument("profile", choices=[*PROFILES, DEFAULT])
    args = parser.parse_args(argv)

    with session_factory()() as session:
        if args.command == "list":
            settings = get_settings()
            print(f"Default: {settings.model_profile}")
            print(f"Trial: {settings.model_profile_trial or 'none'}")
            rows = session.scalars(
                select(LearnerRow).where(LearnerRow.model_profile.is_not(None))
            ).all()
            for row in rows:
                print(f"  {row.model_profile:<8} {row.email or '(anonymous)'}  {row.id}")
            if not rows:
                print("No learners have their own profile.")
            return

        row = session.get(LearnerRow, args.learner_id)
        if row is None:
            sys.exit("No learner with that id.")
        row.model_profile = None if args.profile == DEFAULT else args.profile
        session.commit()
        print(f"{row.email or row.id}: {args.profile}")


if __name__ == "__main__":
    main()
