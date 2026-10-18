"""Validating the learning gauge against retention (TECH_SPEC D26)."""

import uuid
from datetime import UTC, datetime, timedelta

from app.learning.load_report import Answer, Retention, retention_by_zone

T0 = datetime(2026, 1, 1, 9, 0, tzinfo=UTC)
MAP = uuid.uuid4()
DAY = timedelta(days=1)


def answer(key, at, mastered, score, zone="green"):
    return Answer(MAP, key, at, mastered, score, zone)


def test_later_checks_are_credited_to_the_zone_the_idea_was_learned_in():
    report = retention_by_zone(
        [
            answer("a", T0, False, 0.9, "green"),
            answer("b", T0, False, 0.6, "red"),
            answer("b", T0 + timedelta(minutes=5), False, 0.9, "red"),  # learned in red
            answer("a", T0 + DAY, True, 0.9),  # next day: kept
            answer("b", T0 + DAY, True, 0.3),  # next day: forgotten
            answer("a", T0 + 7 * DAY, True, 0.4),  # a week on: forgotten
            answer("a", T0 + 30 * DAY, True, 0.9),  # outside both windows
            answer("c", T0 + DAY, True, None),  # ungraded follow-up turn
        ]
    )
    assert report["green"]["next day"] == Retention(1, 1)
    assert report["green"]["one week"] == Retention(1, 0)
    assert report["red"]["next day"] == Retention(1, 0)
    assert report["yellow"]["next day"].rate is None
