"""Recording active use (TECH_SPEC D70).

While the app is in front of a learner and they've done something recently, the browser
sends a heartbeat each minute (frontend hooks/useActivityHeartbeat.ts). Each one adds a
minute to that learner's row for the day, at most one per MIN_GAP however many tabs send
them, so the total is minutes of actual use. Nothing else is recorded: no pages, no clicks.
"""

import uuid
from collections.abc import Callable
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import delete, func, literal, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models import ActivityDayRow, ReleaseRow

Clock = Callable[[], datetime]  # as app.learning.base's: importing it would be circular

MIN_GAP = timedelta(seconds=45)  # heartbeats closer than this (two tabs) count once
MAX_MINUTES = 24 * 60


class Activity:
    def __init__(self, session: Session, clock: Clock, zone: ZoneInfo) -> None:
        self._session, self._clock, self._zone = session, clock, zone

    def today(self) -> date:
        return self._clock().astimezone(self._zone).date()

    def minute(self, learner_id: uuid.UUID) -> None:
        """One more minute of use today. Atomic, so two tabs at once can't both count."""
        now = self._clock()
        table = ActivityDayRow.__table__
        statement = insert(ActivityDayRow).values(
            learner_id=learner_id, day=self.today(), minutes=1, last_ping_at=now
        )
        statement = statement.on_conflict_do_update(
            index_elements=[table.c.learner_id, table.c.day],
            set_={"minutes": table.c.minutes + 1, "last_ping_at": now},
            where=(table.c.last_ping_at <= now - MIN_GAP) & (table.c.minutes < MAX_MINUTES),
        )
        self._session.execute(statement)
        self._session.commit()


def move_activity(session: Session, source: uuid.UUID, target: uuid.UUID) -> None:
    """An anonymous learner's days become the account's when they sign in, adding up days
    both used. Saved with the caller's commit."""
    table = ActivityDayRow.__table__
    rows = select(
        literal(target, table.c.learner_id.type),
        table.c.day,
        table.c.minutes,
        table.c.last_ping_at,
    ).where(table.c.learner_id == source)
    statement = insert(ActivityDayRow).from_select(
        ["learner_id", "day", "minutes", "last_ping_at"], rows
    )
    statement = statement.on_conflict_do_update(
        index_elements=[table.c.learner_id, table.c.day],
        set_={
            "minutes": func.least(table.c.minutes + statement.excluded.minutes, MAX_MINUTES),
            "last_ping_at": func.greatest(table.c.last_ping_at, statement.excluded.last_ping_at),
        },
    )
    session.execute(statement)
    session.execute(delete(ActivityDayRow).where(ActivityDayRow.learner_id == source))


def purge_old_activity(session: Session, retention_days: int, now: datetime) -> int:
    """Days older than the retention window (two years by default: enough to compare)."""
    cutoff = (now - timedelta(days=retention_days)).date()
    result = session.execute(delete(ActivityDayRow).where(ActivityDayRow.day < cutoff))
    session.commit()
    return getattr(result, "rowcount", 0) or 0


def record_release(session: Session, version: str, now: datetime) -> bool:
    """The first start of a deployed version, for the charts' markers. "dev" isn't one."""
    if not version or version == "dev":
        return False
    statement = (
        insert(ReleaseRow)
        .values(version=version, started_at=now)
        .on_conflict_do_nothing(index_elements=[ReleaseRow.__table__.c.version])
        .returning(ReleaseRow.version)  # nothing when it was there already
    )
    added = session.execute(statement).scalar() is not None
    session.commit()
    return added
