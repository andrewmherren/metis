"""Does the learning gauge mean anything? Retention by the zone an idea was learned in (D26).

docker compose exec backend python -m app.learning.load_report

For each concept, the zone at the time it was learned (its last answer before it was
mastered) is compared with how later checks on it went (answers once it was mastered):
the next day (12 hours to 3 days later) and about a week later (4 to 10 days). If green
learning doesn't retain better than yellow or red, the gauge's thresholds need tuning, or
the gauge needs replacing (it sits behind the LoadGauge interface for exactly that).
"""

import argparse
import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import select

from app.db import session_factory
from app.engine import MasteryPolicy
from app.models import StudyEventRow

WINDOWS = {
    "next day": (timedelta(hours=12), timedelta(days=3)),
    "one week": (timedelta(days=4), timedelta(days=10)),
}
ZONES = ("green", "yellow", "red")


@dataclass(frozen=True, slots=True)
class Answer:
    curriculum_id: uuid.UUID
    concept_key: str
    at: datetime
    mastered_before: bool
    score: float | None
    zone: str | None


@dataclass(frozen=True, slots=True)
class Retention:
    checks: int
    passed: int

    @property
    def rate(self) -> float | None:
        return self.passed / self.checks if self.checks else None


def retention_by_zone(
    answers: Iterable[Answer], pass_score: float = MasteryPolicy().passing_score
) -> dict[str, dict[str, Retention]]:
    """zone → window → how later checks went, for concepts learned in that zone."""
    graded = sorted((a for a in answers if a.score is not None), key=lambda a: a.at)
    learned: dict[tuple, Answer] = {}  # concept → its last answer while still learning it
    for a in graded:
        if not a.mastered_before:
            learned[(a.curriculum_id, a.concept_key)] = a

    counts = {zone: {window: [0, 0] for window in WINDOWS} for zone in ZONES}
    for a in graded:
        origin = learned.get((a.curriculum_id, a.concept_key))
        if a.score is None or not a.mastered_before or origin is None or origin.zone not in counts:
            continue
        delay = a.at - origin.at
        for window, (start, end) in WINDOWS.items():
            if start <= delay <= end:
                counts[origin.zone][window][0] += 1
                counts[origin.zone][window][1] += a.score >= pass_score
    return {
        zone: {window: Retention(*pair) for window, pair in windows.items()}
        for zone, windows in counts.items()
    }


def main(argv: list[str] | None = None) -> None:
    argparse.ArgumentParser(prog="python -m app.learning.load_report").parse_args(argv)
    with session_factory()() as session:
        rows = session.scalars(select(StudyEventRow).where(StudyEventRow.kind == "answer"))
        answers = [
            Answer(
                r.curriculum_id, r.concept_key, r.occurred_at, r.mastered_before, r.score, r.zone
            )
            for r in rows
        ]
    report = retention_by_zone(answers)
    print(f"{'learned in':<12}" + "".join(f"{w:>22}" for w in WINDOWS))
    for zone, windows in report.items():
        cells = []
        for r in windows.values():
            cells.append(f"{r.rate:.0%} of {r.checks} checks" if r.checks else "no checks yet")
        print(f"{zone:<12}" + "".join(f"{c:>22}" for c in cells))


if __name__ == "__main__":
    main()
