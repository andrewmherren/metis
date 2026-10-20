"""Minutes of active use, for the engagement charts (TECH_SPEC D70)."""

from datetime import UTC, date, datetime, timedelta

from sqlalchemy import select

from app.analytics.activity import purge_old_activity, record_release
from app.models import ActivityDayRow, ReleaseRow

from .identity import signed_in
from .test_learning_flow import start


def minutes(session) -> dict[date, int]:
    session.expire_all()
    return {row.day: row.minutes for row in session.scalars(select(ActivityDayRow))}


def test_a_minute_counts_once_however_many_tabs_send_it(client, clock, session):
    start(client)  # a learner now
    assert client.post("/api/activity").status_code == 204
    client.post("/api/activity")  # a second tab, a second later
    assert minutes(session) == {date(2026, 1, 1): 1}
    clock.advance(minutes=1)
    client.post("/api/activity")
    assert minutes(session) == {date(2026, 1, 1): 2}


def test_a_day_is_the_app_time_zones_day(client, clock, session):
    start(client)  # 09:00 UTC on Jan 1: 03:00 in Chicago
    clock.advance(hours=17)  # 02:00 UTC on Jan 2 is still Jan 1 there
    client.post("/api/activity")
    clock.advance(hours=5)  # 07:00 UTC: Jan 2 there too
    client.post("/api/activity")
    assert minutes(session) == {date(2026, 1, 1): 1, date(2026, 1, 2): 1}


def test_a_visitor_has_nothing_counted(client, session):
    assert client.post("/api/activity").status_code == 204
    assert minutes(session) == {}


def test_signing_in_adds_a_visitors_minutes_to_the_account(accounts, session):
    start(accounts)  # anonymous, with a cookie
    accounts.post("/api/activity")
    signed_in(accounts)
    accounts.post("/api/activity")  # the account's own minute, the same day
    assert accounts.post("/api/session").status_code == 200  # brings the visitor's over

    session.expire_all()
    [row] = session.scalars(select(ActivityDayRow)).all()  # one learner, one day
    assert row.minutes == 2


def test_old_days_expire(client, clock, session):
    start(client)
    client.post("/api/activity")
    later = clock.now + timedelta(days=761)
    assert purge_old_activity(session, 760, later) == 1
    assert minutes(session) == {}


def test_a_release_is_recorded_once_and_dev_builds_not_at_all(session):
    now = datetime(2026, 1, 1, tzinfo=UTC)
    assert record_release(session, "abc123", now)
    assert not record_release(session, "abc123", now)  # the same build, restarted
    assert not record_release(session, "dev", now)
    assert [r.version for r in session.scalars(select(ReleaseRow))] == ["abc123"]
