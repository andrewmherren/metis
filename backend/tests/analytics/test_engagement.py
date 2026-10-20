"""Engagement figures (TECH_SPEC D70): a few learners over a few weeks, with known answers.

The calendar: Monday 2026-03-02 and Monday 2026-03-09 are full weeks; today is Monday
2026-03-16, so its week has only just begun.
"""

from collections.abc import Hashable
from datetime import date

import pytest

from app.analytics.engagement import Use, engagement, percentile

TODAY = date(2026, 3, 16)


def d(month: int, day: int) -> date:
    return date(2026, month, day)


# a: new on Mar 3, back the next week.        b: new on Mar 10.
# c: first came Feb 20; back on Mar 4 after a gap, then gone.
# d: first came Feb 23, used it Feb 24 and Mar 5, then gone.
# e: new on Mar 6, never back.
USES = [
    Use("a", d(3, 3), 10),
    Use("a", d(3, 10), 10),
    Use("a", d(3, 15), 20),
    Use("b", d(3, 10), 5),
    Use("b", d(3, 15), 30),
    Use("c", d(2, 20), 5),
    Use("c", d(3, 4), 5),
    Use("d", d(2, 23), 8),
    Use("d", d(2, 24), 8),
    Use("d", d(3, 5), 8),
    Use("e", d(3, 6), 3),
]
FIRST: dict[Hashable, date] = {
    "a": d(3, 3),
    "b": d(3, 10),
    "c": d(2, 20),
    "d": d(2, 23),
    "e": d(3, 6),
}
LESSONS = [("a", d(3, 5)), ("b", d(3, 15)), ("a", d(3, 12))]


@pytest.fixture
def figures():
    return engagement(USES, FIRST, LESSONS, TODAY, days=14)


def test_daily_active_weekly_monthly_and_stickiness(figures):
    by_day = {p.day: p for p in figures.days}
    sunday = by_day[d(3, 15)]
    assert (sunday.active, sunday.weekly, sunday.monthly) == (2, 2, 5)
    assert sunday.stickiness == pytest.approx(2 / 5)
    assert not sunday.partial and by_day[TODAY].partial
    assert by_day[d(3, 10)].new == 1  # b


def test_minutes_are_a_median_with_a_band_for_the_middle_90_percent(figures):
    sunday = next(p for p in figures.days if p.day == d(3, 15))
    assert sunday.median_minutes == 25  # 20 and 30
    assert sunday.low_minutes == pytest.approx(20.5)
    assert sunday.high_minutes == pytest.approx(29.5)
    quiet = next(p for p in figures.days if p.day == d(3, 11))
    assert quiet.median_minutes is None


def test_growth_accounting_splits_each_week(figures):
    by_week = {w.start: w for w in figures.weeks}
    first = by_week[d(3, 2)]  # a and e new; d retained; c returning; nobody from Feb 23 lost
    assert (first.active, first.new, first.retained, first.returning, first.lost) == (
        4,
        2,
        1,
        1,
        0,
    )
    assert first.quick_ratio is None  # nobody lost: no ratio
    second = by_week[d(3, 9)]  # a retained, b new; c, d and e lost
    assert (second.active, second.new, second.retained, second.returning, second.lost) == (
        2,
        1,
        1,
        0,
        3,
    )
    assert second.quick_ratio == pytest.approx(1 / 3)  # shrinking
    current = by_week[TODAY]  # only just begun: a, b and the rest may yet come
    assert current.partial and current.lost == 0 and current.quick_ratio is None


def test_activation_counts_only_new_learners_whose_first_week_is_over(figures):
    by_week = {w.start: w for w in figures.weeks}
    assert by_week[d(3, 2)].activated == pytest.approx(0.5)  # a did, e didn't
    assert by_week[d(3, 9)].activated is None  # b's first 7 days end today
    assert by_week[d(3, 9)].lessons_per_active == pytest.approx(2 / 2)


def test_retention_by_first_week_waits_for_each_week_to_end(figures):
    cohorts = {c.start: c for c in figures.cohorts}
    march = cohorts[d(3, 2)]  # a and e
    assert march.size == 2
    assert march.retention == [0.5, None, None, None]  # a came back; the rest is to come
    february = cohorts[d(2, 16)]  # c
    assert february.retention[:2] == [0.0, 1.0]  # back in its second week


def test_days_of_the_week_use_complete_days_only(figures):
    by_name = {w.name: w for w in figures.weekdays}
    assert by_name["Sun"].average_active == pytest.approx(1.0)  # Mar 8: 0, Mar 15: 2
    assert by_name["Sun"].median_minutes == 25
    assert by_name["Mon"].average_active == 0  # Mar 9; today isn't over


def test_the_headline_compares_the_last_7_days_with_the_7_before(figures):
    headline = figures.headline
    assert headline.weekly_active == 2  # Mar 9 to 15
    assert headline.weekly_active_before == 4  # Mar 2 to 8
    assert headline.quick_ratio == pytest.approx(1 / 3)  # the last complete week
    assert headline.monthly_active == 5


def test_percentiles_interpolate_between_ranks():
    assert percentile([], 0.5) is None
    assert percentile([7], 0.95) == 7
    assert percentile([1, 2, 3, 4], 0.5) == 2.5
    assert percentile([0, 10], 0.05) == pytest.approx(0.5)
