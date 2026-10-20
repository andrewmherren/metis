"""Engagement figures from days of use (TECH_SPEC D70). Pure: data in, figures out.

Each figure answers one question an operator asks, in the forms analytics tools settled on:
- **How many use it?** Active learners per day, and over the trailing 7 and 28 days (DAU,
  WAU, MAU); stickiness, DAU over MAU, says how much of the month's audience is here on a
  given day.
- **Is it growing?** Growth accounting, week by week: this week's active learners are new,
  retained from last week, or returning after a gap, and last week's who didn't come back
  are lost. The quick ratio, (new + returning) / lost, is above 1 while the active base
  grows (Sequoia's "Measuring product health"; Amplitude's growth accounting).
- **Do they stay?** Retention by the week a learner first used it: the share still active 1,
  2, 4 and 8 weeks later. A curve that flattens means those who stay, stay.
- **How long?** Minutes per active learner per day as a median with the 5th to 95th
  percentile band: time spent is skewed, so an average says little.
- **When?** Active learners and minutes by day of the week.
- **Does it work for them?** Activation: the share of each week's new learners who finish a
  lesson within their first 7 days; and lessons finished per active learner, so more time
  isn't mistaken for success when it could mean struggling.

"Active" means at least a minute of use that day (analytics/activity.py). Weeks start on
Monday. A day or week still in progress is marked, and figures that need time to pass
(retention, activation) are None until it has.
"""

import math
from collections import defaultdict
from collections.abc import Hashable, Iterable, Sequence
from dataclasses import dataclass
from datetime import date, timedelta

RETENTION_WEEKS = (1, 2, 4, 8)
COHORTS = 12  # signup weeks shown in the retention table
WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


@dataclass(frozen=True, slots=True)
class Use:
    """One learner's minutes on one day."""

    learner: Hashable
    day: date
    minutes: int


@dataclass(frozen=True, slots=True)
class DayPoint:
    day: date
    partial: bool  # today, so far
    active: int  # DAU
    weekly: int  # active in the 7 days ending here (WAU)
    monthly: int  # active in the 28 days ending here (MAU)
    stickiness: float | None  # active / monthly
    new: int  # first ever day of use
    median_minutes: float | None  # per active learner
    low_minutes: float | None  # 5th percentile
    high_minutes: float | None  # 95th percentile


@dataclass(frozen=True, slots=True)
class WeekPoint:
    start: date  # a Monday
    partial: bool  # this week, so far
    active: int
    new: int
    retained: int  # active last week too
    returning: int  # back after at least a week away
    lost: int  # active last week, not this one (0 until this one is over)
    quick_ratio: float | None  # (new + returning) / lost; None with nobody lost (yet)
    lessons_per_active: float | None
    activated: float | None  # new learners who finished a lesson within 7 days


@dataclass(frozen=True, slots=True)
class Cohort:
    start: date  # the week they first used it
    size: int
    retention: list[float | None]  # at each of RETENTION_WEEKS; None until that week's over


@dataclass(frozen=True, slots=True)
class WeekdayPoint:
    name: str
    average_active: float | None
    median_minutes: float | None


@dataclass(frozen=True, slots=True)
class Headline:
    """The last 7 complete days, against the 7 before (the month: the 28 before)."""

    daily_active: float
    daily_active_before: float
    weekly_active: int
    weekly_active_before: int
    monthly_active: int
    monthly_active_before: int
    stickiness: float | None
    median_minutes: float | None
    median_minutes_before: float | None
    quick_ratio: float | None  # last complete week


@dataclass(frozen=True, slots=True)
class Engagement:
    headline: Headline
    days: list[DayPoint]
    weeks: list[WeekPoint]
    cohorts: list[Cohort]
    weekdays: list[WeekdayPoint]


def engagement(
    uses: Iterable[Use],
    first_days: dict[Hashable, date],
    lessons: Iterable[tuple[Hashable, date]],
    today: date,
    days: int,
) -> Engagement:
    """Figures for the `days` ending today. `uses` must reach back 28 days further (for the
    month figures) and to the cohorts' first weeks; `first_days` is each learner's first day
    of use ever; `lessons` are (learner, day) for each lesson finished."""
    by_day: dict[date, dict[Hashable, int]] = defaultdict(dict)
    for use in uses:
        if use.minutes > 0:
            by_day[use.day][use.learner] = use.minutes
    finished = list(lessons)
    start = today - timedelta(days=days - 1)
    series = [_day(by_day, first_days, start + timedelta(days=i), today) for i in range(days)]
    weeks = _weeks(by_day, first_days, finished, _monday(start), today)
    return Engagement(
        headline=_headline(by_day, today, weeks),
        days=series,
        weeks=weeks,
        cohorts=_cohorts(by_day, first_days, today),
        weekdays=_weekdays(by_day, start, today),
    )


# --- days ---


def _day(
    by_day: dict[date, dict[Hashable, int]],
    first_days: dict[Hashable, date],
    day: date,
    today: date,
) -> DayPoint:
    minutes = sorted(by_day.get(day, {}).values())
    monthly = len(_active_between(by_day, day - timedelta(days=27), day))
    return DayPoint(
        day=day,
        partial=day == today,
        active=len(minutes),
        weekly=len(_active_between(by_day, day - timedelta(days=6), day)),
        monthly=monthly,
        stickiness=len(minutes) / monthly if monthly else None,
        new=sum(1 for first in first_days.values() if first == day),
        median_minutes=percentile(minutes, 0.5),
        low_minutes=percentile(minutes, 0.05),
        high_minutes=percentile(minutes, 0.95),
    )


def _active_between(by_day: dict[date, dict[Hashable, int]], first: date, last: date) -> set:
    active: set = set()
    day = first
    while day <= last:
        active.update(by_day.get(day, {}))
        day += timedelta(days=1)
    return active


# --- weeks ---


def _weeks(
    by_day: dict[date, dict[Hashable, int]],
    first_days: dict[Hashable, date],
    finished: Sequence[tuple[Hashable, date]],
    first_week: date,
    today: date,
) -> list[WeekPoint]:
    weeks = []
    week = first_week
    while week <= today:
        last = week + timedelta(days=6)
        active = _active_between(by_day, week, last)
        before = _active_between(by_day, week - timedelta(days=7), week - timedelta(days=1))
        new = {who for who, first in first_days.items() if week <= first <= last}
        returning = active - before - new
        partial = last >= today
        # Nobody is lost from a week still in progress: they may yet come back in it.
        lost = set() if partial else before - active
        lessons = sum(1 for _, day in finished if week <= day <= last)
        weeks.append(
            WeekPoint(
                start=week,
                partial=partial,
                active=len(active),
                new=len(new),
                retained=len((active & before) - new),
                returning=len(returning),
                lost=len(lost),
                quick_ratio=(len(new) + len(returning)) / len(lost) if lost else None,
                lessons_per_active=lessons / len(active) if active else None,
                activated=_activated(new, first_days, finished, today),
            )
        )
        week += timedelta(days=7)
    return weeks


def _activated(
    new: set,
    first_days: dict[Hashable, date],
    finished: Sequence[tuple[Hashable, date]],
    today: date,
) -> float | None:
    """Of new learners whose first 7 days are over, the share who finished a lesson in them."""
    settled = {who for who in new if first_days[who] + timedelta(days=6) < today}
    if not settled:
        return None
    activated = {
        who
        for who, day in finished
        if who in settled and first_days[who] <= day <= first_days[who] + timedelta(days=6)
    }
    return len(activated) / len(settled)


# --- retention by first week ---


def _cohorts(
    by_day: dict[date, dict[Hashable, int]], first_days: dict[Hashable, date], today: date
) -> list[Cohort]:
    groups: dict[date, set] = defaultdict(set)
    for who, first in first_days.items():
        groups[_monday(first)].add(who)
    out = []
    for week in sorted(groups)[-COHORTS:]:
        members = groups[week]
        retention: list[float | None] = []
        for offset in RETENTION_WEEKS:
            start = week + timedelta(days=7 * offset)
            end = start + timedelta(days=6)
            if end >= today:
                retention.append(None)  # that week isn't over yet
            else:
                back = _active_between(by_day, start, end) & members
                retention.append(len(back) / len(members))
        out.append(Cohort(week, len(members), retention))
    return out


# --- days of the week ---


def _weekdays(
    by_day: dict[date, dict[Hashable, int]], start: date, today: date
) -> list[WeekdayPoint]:
    counts: dict[int, list[int]] = defaultdict(list)
    minutes: dict[int, list[int]] = defaultdict(list)
    day = start
    while day < today:  # complete days only
        learners = by_day.get(day, {})
        counts[day.weekday()].append(len(learners))
        minutes[day.weekday()].extend(learners.values())
        day += timedelta(days=1)
    return [
        WeekdayPoint(
            name=WEEKDAYS[i],
            average_active=sum(counts[i]) / len(counts[i]) if counts[i] else None,
            median_minutes=percentile(sorted(minutes[i]), 0.5),
        )
        for i in range(7)
    ]


# --- headline ---


def _headline(
    by_day: dict[date, dict[Hashable, int]], today: date, weeks: list[WeekPoint]
) -> Headline:
    yesterday = today - timedelta(days=1)
    week = [yesterday - timedelta(days=i) for i in range(7)]
    before = [day - timedelta(days=7) for day in week]
    month = _active_between(by_day, yesterday - timedelta(days=27), yesterday)
    month_before_end = yesterday - timedelta(days=28)
    daily = _mean([len(by_day.get(day, {})) for day in week])
    complete = [w for w in weeks if not w.partial]
    return Headline(
        daily_active=daily,
        daily_active_before=_mean([len(by_day.get(day, {})) for day in before]),
        weekly_active=len(_active_between(by_day, week[-1], week[0])),
        weekly_active_before=len(_active_between(by_day, before[-1], before[0])),
        monthly_active=len(month),
        monthly_active_before=len(
            _active_between(by_day, month_before_end - timedelta(days=27), month_before_end)
        ),
        stickiness=_mean([len(by_day.get(yesterday - timedelta(days=i), {})) for i in range(28)])
        / len(month)
        if month
        else None,
        median_minutes=percentile(
            sorted(m for day in week for m in by_day.get(day, {}).values()), 0.5
        ),
        median_minutes_before=percentile(
            sorted(m for day in before for m in by_day.get(day, {}).values()), 0.5
        ),
        quick_ratio=complete[-1].quick_ratio if complete else None,
    )


# --- arithmetic ---


def percentile(ordered: Sequence[float], q: float) -> float | None:
    """The q-th quantile of sorted values, interpolating between ranks (as numpy's default
    does); None for none."""
    if not ordered:
        return None
    position = (len(ordered) - 1) * q
    low, high = math.floor(position), math.ceil(position)
    return ordered[low] + (ordered[high] - ordered[low]) * (position - low)


def _mean(values: Sequence[float]) -> float:
    return sum(values) / len(values) if values else 0.0


def _monday(day: date) -> date:
    return day - timedelta(days=day.weekday())
