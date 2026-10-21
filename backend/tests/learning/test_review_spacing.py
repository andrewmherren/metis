"""Spreading due reviews through a day, below the HTTP layer (TECH_SPEC D73)."""

from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from app.engine import Reason
from app.learning import Path, RestView
from app.learning.base import Day
from app.learning.repository import Repository
from app.learning.views import WhyCode
from app.models import CurriculumRow, LessonRow

CHICAGO = ZoneInfo("America/Chicago")


def learn_everything(session, principal, curriculum_id, at: datetime) -> list[str]:
    """Every idea on the map passed by a check at `at`, as if learned that day."""
    repo = Repository(session, principal.learner_id)
    curriculum = session.get(CurriculumRow, curriculum_id)
    keys = [c.key for c in curriculum.concepts]
    learner = repo.learner(curriculum_id)
    for key in keys:
        learner.record_check(key, 0.8, at)
    repo.save_learner(curriculum_id, learner)
    session.commit()
    return keys


def finish(session, curriculum_id, key, reason: Reason, at: datetime, why=WhyCode.REVIEW):
    session.add(
        LessonRow(
            curriculum_id=curriculum_id,
            concept_key=key,
            reason=reason.value,
            why=why.value,
            new_terms=[],
            messages=[],
            created_at=at,
            finished_at=at,
        )
    )
    session.commit()


def test_with_everything_learned_the_course_rests_until_the_next_review(
    session, clock, make, principal, curriculum_id
):
    learn_everything(session, principal, curriculum_id, clock())
    result = make(Path).next(curriculum_id)
    assert isinstance(result, RestView)
    assert not result.limit_reached
    assert result.next_at is not None and result.next_at > clock()


def test_after_the_days_limit_the_course_rests_until_tomorrow(
    session, clock, make, principal, curriculum_id
):
    keys = learn_everything(session, principal, curriculum_id, clock())
    clock.advance(days=30)  # every review due
    session.get(CurriculumRow, curriculum_id).review_limit = 3
    for key in keys[:3]:
        finish(session, curriculum_id, key, Reason.REVIEW, clock())

    result = make(Path).next(curriculum_id)

    assert result == RestView(limit_reached=True, next_at=Day.of(clock(), CHICAGO).end)


def test_under_the_limit_the_most_forgotten_review_comes(
    session, clock, make, principal, curriculum_id
):
    learn_everything(session, principal, curriculum_id, clock())
    clock.advance(days=30)
    result = make(Path).next(curriculum_id)
    assert result.reason is Reason.REVIEW  # type: ignore[union-attr]


def test_only_lessons_count_toward_every_nth_lesson(session, clock, principal, curriculum_id):
    key = session.get(CurriculumRow, curriculum_id).concepts[0].key
    for reason in (Reason.VERIFY, Reason.REVIEW, Reason.NEW, Reason.RETRIEVAL, Reason.CONTINUE):
        clock.advance(minutes=5)
        finish(session, curriculum_id, key, reason, clock())
    repo = Repository(session, principal.learner_id)
    assert repo.lessons_since_last(curriculum_id, Reason.VERIFY) == 2  # not the 2 reviews
    assert repo.last_finished_reason(curriculum_id) is Reason.CONTINUE


def test_todays_reviews_count_early_ones_but_not_practice_or_yesterday(
    session, clock, principal, curriculum_id
):
    key = session.get(CurriculumRow, curriculum_id).concepts[0].key
    today = Day.of(clock(), CHICAGO)
    finish(session, curriculum_id, key, Reason.REVIEW, today.start - timedelta(minutes=1))
    finish(session, curriculum_id, key, Reason.REVIEW, today.start)
    finish(session, curriculum_id, key, Reason.RETRIEVAL, today.start + timedelta(hours=1))
    finish(session, curriculum_id, key, Reason.REVIEW, today.start, why=WhyCode.PRACTICE)
    finish(session, curriculum_id, key, Reason.NEW, today.start)
    repo = Repository(session, principal.learner_id)
    assert repo.reviews_finished_since(curriculum_id, today.start) == 2


def test_a_day_runs_midnight_to_midnight_in_the_apps_time_zone():
    late_evening_utc = datetime(2026, 10, 21, 3, 30, tzinfo=UTC)  # 22:30 the 20th in Chicago
    day = Day.of(late_evening_utc, CHICAGO)
    assert day.start == datetime(2026, 10, 20, 5, 0, tzinfo=UTC)  # midnight CDT
    assert day.end == datetime(2026, 10, 21, 5, 0, tzinfo=UTC)
