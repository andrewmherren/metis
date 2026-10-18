"""What the model calls cost, from the usage table (review A5; profile trials, D32).

docker compose exec backend python -m app.accounts.usage_report             # last 7 days
docker compose exec backend python -m app.accounts.usage_report --days 1
"""

import argparse
from collections import defaultdict
from collections.abc import Callable, Iterable
from datetime import UTC, datetime, timedelta

from app.accounts.usage import spent_since
from app.db import session_factory
from app.models import ModelUsageRow


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m app.accounts.usage_report")
    parser.add_argument("--days", type=int, default=7)
    args = parser.parse_args(argv)
    since = datetime.now(UTC) - timedelta(days=args.days)
    with session_factory()() as session:
        rows = spent_since(session, since)
    print(report(rows, args.days))


def report(rows: list[ModelUsageRow], days: int) -> str:
    total = sum(r.cost_usd for r in rows)
    searches = sum(r.web_searches for r in rows)
    lines = [
        f"Last {days} day(s): ${total:.2f} over {len(rows)} calls ({searches} web searches)",
        "",
        *_table("By day", rows, lambda r: r.occurred_at.date().isoformat()),
        *_table("By task", rows, lambda r: r.task),
        *_table("By model", rows, lambda r: r.model),
        *_table("By profile", rows, lambda r: r.profile),
        *_table("Top learners", rows, lambda r: str(r.learner_id or "(none)"), limit=10),
    ]
    lessons = [r for r in rows if r.task == "Lesson"]
    if lessons:
        lesson_maps = {(r.curriculum_id, r.occurred_at.date()) for r in lessons}
        per_lesson = sum(
            r.cost_usd for r in rows if (r.curriculum_id, r.occurred_at.date()) in lesson_maps
        )
        lines.append(
            f"Average cost per lesson (everything on those maps those days): "
            f"${per_lesson / len(lessons):.3f}"
        )
    return "\n".join(lines)


def _table(
    title: str,
    rows: Iterable[ModelUsageRow],
    key: Callable[[ModelUsageRow], str],
    limit: int | None = None,
) -> list[str]:
    cost: dict[str, float] = defaultdict(float)
    calls: dict[str, int] = defaultdict(int)
    for row in rows:
        cost[key(row)] += row.cost_usd
        calls[key(row)] += 1
    ranked = sorted(cost, key=lambda k: -cost[k])[:limit]
    width = max((len(k) for k in ranked), default=0)
    return [
        f"{title}:",
        *(f"  {k:<{width}}  ${cost[k]:>8.3f}  {calls[k]:>5} calls" for k in ranked),
        "",
    ]


if __name__ == "__main__":
    main()
