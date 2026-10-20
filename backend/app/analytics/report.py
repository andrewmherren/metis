"""The engagement report for the admin dashboard (TECH_SPEC D70): the rows the figures need,
read from the database, then analytics/engagement.py does the arithmetic."""

import uuid
from collections.abc import Hashable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import ColumnElement, Select, func, select
from sqlalchemy.orm import Session

from app.analytics.engagement import COHORTS, RETENTION_WEEKS, Engagement, Use, engagement
from app.models import ActivityDayRow, CurriculumRow, LessonRow, ReleaseRow


@dataclass(frozen=True, slots=True)
class Release:
    version: str
    day: date


@dataclass(frozen=True, slots=True)
class EngagementReport:
    figures: Engagement
    releases: list[Release]  # markers: what shipped when
    time_zone: str


def engagement_report(
    session: Session,
    now: datetime,
    zone: ZoneInfo,
    days: int,
    excluded: Select[uuid.UUID],
) -> EngagementReport:
    """The last `days` days, for everyone but `excluded` (the admins: their own use would
    swamp a small app's numbers)."""
    today = now.astimezone(zone).date()
    start = today - timedelta(days=days - 1)
    # Far enough back for the month figures and for every cohort's retention weeks.
    since = min(
        start - timedelta(days=35),
        today - timedelta(weeks=COHORTS + max(RETENTION_WEEKS) + 1),
    )
    counted: ColumnElement[bool] = ~ActivityDayRow.learner_id.in_(excluded)

    uses = [
        Use(learner, day, minutes)
        for learner, day, minutes in session.execute(
            select(ActivityDayRow.learner_id, ActivityDayRow.day, ActivityDayRow.minutes).where(
                ActivityDayRow.day >= since, counted
            )
        )
    ]
    first_days: dict[Hashable, date] = {
        learner: first
        for learner, first in session.execute(
            select(ActivityDayRow.learner_id, func.min(ActivityDayRow.day))
            .where(counted)
            .group_by(ActivityDayRow.learner_id)
        )
    }
    lessons = [
        (owner, finished.astimezone(zone).date())
        for owner, finished in session.execute(
            select(CurriculumRow.owner_id, LessonRow.finished_at)
            .join(CurriculumRow, CurriculumRow.id == LessonRow.curriculum_id)
            .where(
                LessonRow.finished_at >= datetime.combine(since, datetime.min.time(), zone),
                CurriculumRow.owner_id.is_not(None),
                ~CurriculumRow.owner_id.in_(excluded),
            )
        )
        if finished is not None
    ]
    releases = [
        Release(version, started.astimezone(zone).date())
        for version, started in session.execute(
            select(ReleaseRow.version, ReleaseRow.started_at).order_by(ReleaseRow.started_at)
        )
        if started.astimezone(zone).date() >= start
    ]
    return EngagementReport(
        engagement(uses, first_days, lessons, today, days),
        releases,
        zone.key,
    )
