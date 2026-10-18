"""Retention for the security log and idle anonymous learners (review S8, B6)."""

from datetime import timedelta

from app.accounts import Learners, SecurityKind, record_security
from app.audit.retention import purge_idle_anonymous, purge_security_events
from app.domain import LearnerKind
from app.models import CurriculumRow, CurriculumStatus, LearnerRow, SecurityEventRow


def a_map(session, owner, now):
    row = CurriculumRow(owner_id=owner, topic="t", status=CurriculumStatus.ACTIVE, created_at=now)
    session.add(row)
    session.commit()
    return row.id


def test_idle_anonymous_learners_go_with_their_maps_but_accounts_stay(session, clock):
    learners = Learners(session, clock, None)
    idle, _ = learners.create_anonymous()
    idle_map = a_map(session, idle.learner_id, clock.now)
    account = LearnerRow(
        kind=LearnerKind.ACCOUNT.value, settings={}, created_at=clock.now, last_seen_at=clock.now
    )
    session.add(account)
    session.commit()

    clock.advance(days=91)
    active, _ = learners.create_anonymous()  # seen just now
    assert purge_idle_anonymous(session, 90, clock.now) == 1
    assert session.get(LearnerRow, idle.learner_id) is None
    assert session.get(CurriculumRow, idle_map) is None  # deleting a learner cascades
    assert session.get(LearnerRow, active.learner_id) is not None
    assert session.get(LearnerRow, account.id) is not None  # accounts are never purged


def test_the_security_log_is_kept_for_its_window(session, clock):
    record_security(session, SecurityKind.SIGNED_IN, None, clock.now - timedelta(days=400))
    record_security(session, SecurityKind.SIGNED_IN, None, clock.now)
    session.commit()
    assert purge_security_events(session, 365, clock.now) == 1
    assert session.query(SecurityEventRow).count() == 1
