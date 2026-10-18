"""Try a model profile on particular learners (TECH_SPEC D32; profiles in app/llm/profiles.py).

docker compose exec backend python -m app.llm.assign list                   # who has what
docker compose exec backend python -m app.llm.assign set you@example.com fast
docker compose exec backend python -m app.llm.assign set <learner id> default  # back to default

A learner's assignment wins over MODEL_PROFILE and MODEL_PROFILE_TRIAL. It takes effect on
their next request.
"""

import argparse
import sys
import uuid

from sqlalchemy import or_, select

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
    assign.add_argument("learner", help="an account's email, or a learner id")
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

        rows = session.scalars(select(LearnerRow).where(_matches(args.learner))).all()
        if len(rows) != 1:
            sys.exit(f"Found {len(rows)} learners matching {args.learner!r}; need exactly one.")
        row = rows[0]
        row.model_profile = None if args.profile == DEFAULT else args.profile
        session.commit()
        print(f"{row.email or row.id}: {args.profile}")


def _matches(learner: str):
    try:
        return LearnerRow.id == uuid.UUID(learner)
    except ValueError:
        return or_(LearnerRow.email == learner, LearnerRow.email.ilike(learner))


if __name__ == "__main__":
    main()
