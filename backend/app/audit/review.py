"""Review the audit trail from the terminal (for Drew and Claude).

docker compose exec backend python -m app.audit.review notes            # open dev notes
docker compose exec backend python -m app.audit.review note 42          # note + timeline
docker compose exec backend python -m app.audit.review note 42 --full   # with prompts/output
docker compose exec backend python -m app.audit.review recent --minutes 30
docker compose exec backend python -m app.audit.review resolve 42 43
"""

import argparse
import json
import uuid
from collections.abc import Iterable
from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from app.audit.recorder import Kind
from app.db import session_factory
from app.models import AuditEventRow

TRUNCATE = 300
# Long free-text fields: truncated unless --full.
LONG_FIELDS = {"system", "prompt", "output", "conversation", "traceback", "messages", "concepts"}


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m app.audit.review")
    sub = parser.add_subparsers(dest="command", required=True)

    notes = sub.add_parser("notes", help="list dev notes")
    notes.add_argument("--all", action="store_true", help="include resolved notes")

    note = sub.add_parser("note", help="a dev note with the events leading up to it")
    note.add_argument("id", type=int)
    note.add_argument("--minutes", type=int, default=15, help="how far back to look")
    note.add_argument("--full", action="store_true", help="don't truncate long fields")

    recent = sub.add_parser("recent", help="recent events")
    recent.add_argument("--minutes", type=int, default=30)
    recent.add_argument("--curriculum", type=uuid.UUID)
    recent.add_argument("--full", action="store_true")

    resolve = sub.add_parser("resolve", help="mark dev notes resolved")
    resolve.add_argument("ids", type=int, nargs="+")

    args = parser.parse_args(argv)
    with session_factory()() as session:
        if args.command == "notes":
            query = select(AuditEventRow).where(AuditEventRow.kind == Kind.DEV_NOTE.value)
            if not args.all:
                query = query.where(AuditEventRow.resolved_at.is_(None))
            rows = list(session.scalars(query.order_by(AuditEventRow.occurred_at)))
            if not rows:
                print("No dev notes.")
            for row in rows:
                state = "resolved" if row.resolved_at else "open"
                print(f"#{row.id}  {_time(row.occurred_at)}  [{state}]  {row.summary}")

        elif args.command == "note":
            row = session.get(AuditEventRow, args.id)
            if row is None or row.kind != Kind.DEV_NOTE.value:
                raise SystemExit(f"No dev note #{args.id}")
            print(f"DEV NOTE #{row.id} at {_time(row.occurred_at)} on {row.data.get('page')}")
            print(f"\n{row.data.get('text')}\n")
            print("Client:", json.dumps(row.data.get("client"), indent=2))
            print("Snapshot:", _render(row.data.get("snapshot"), args.full, indent=2))
            start = row.occurred_at - timedelta(minutes=args.minutes)
            print(f"\nTimeline ({args.minutes} min before the note):")
            _print_events(session, start, row.occurred_at, row.curriculum_id, args.full)

        elif args.command == "recent":
            end = datetime.now(UTC)
            start = end - timedelta(minutes=args.minutes)
            _print_events(session, start, end, args.curriculum, args.full)

        elif args.command == "resolve":
            now = datetime.now(UTC)
            for note_id in args.ids:
                row = session.get(AuditEventRow, note_id)
                if row is None or row.kind != Kind.DEV_NOTE.value:
                    print(f"#{note_id}: not a dev note")
                    continue
                row.resolved_at = now
                print(f"#{note_id}: resolved")
            session.commit()


def _print_events(session, start, end, curriculum_id, full: bool) -> None:
    query = select(AuditEventRow).where(
        AuditEventRow.occurred_at >= start, AuditEventRow.occurred_at <= end
    )
    if curriculum_id is not None:
        query = query.where(AuditEventRow.curriculum_id == curriculum_id)
    rows: Iterable[AuditEventRow] = session.scalars(query.order_by(AuditEventRow.id))
    for row in rows:
        took = f" ({row.duration_ms} ms)" if row.duration_ms is not None else ""
        print(f"\n{_time(row.occurred_at)}  {row.kind:<10} {row.summary}{took}")
        if row.data:
            print(_render(row.data, full, indent=4))


def _render(value, full: bool, indent: int) -> str:
    def shorten(obj, key=None):
        if not full and key in LONG_FIELDS and not isinstance(obj, str):
            obj = json.dumps(obj, ensure_ascii=False)  # collapse big structures to one line
        if isinstance(obj, dict):
            return {k: shorten(v, k) for k, v in obj.items()}
        if isinstance(obj, list):
            return [shorten(v) for v in obj]
        if isinstance(obj, str) and not full and key in LONG_FIELDS and len(obj) > TRUNCATE:
            return f"{obj[:TRUNCATE]}… [{len(obj)} chars; use --full]"
        return obj

    text = json.dumps(shorten(value), indent=2, ensure_ascii=False)
    return "\n".join(" " * indent + line for line in text.splitlines())


def _time(moment: datetime) -> str:
    return moment.astimezone().strftime("%Y-%m-%d %H:%M:%S")


if __name__ == "__main__":
    main()
