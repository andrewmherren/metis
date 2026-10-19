"""Moving an account's history to its new sign-in user after a pool rebuild."""

from contextlib import nullcontext
from datetime import UTC, datetime

from sqlalchemy import select

from app.accounts.groups import ADMIN_GROUP, groups_of
from app.accounts.relink import main
from app.models import CurriculumRow, LearnerRow

from .test_admin import admin  # noqa: F401 (fixture)
from .test_learning_flow import start

NEW_ISSUER = "https://cognito-idp.us-east-1.amazonaws.com/us-east-1_NEW"


def _fresh(session) -> LearnerRow:
    now = datetime(2026, 10, 19, tzinfo=UTC)
    row = LearnerRow(
        kind="account",
        oidc_issuer=NEW_ISSUER,
        oidc_subject="new-subject",
        email="Boss@Example.test",
        email_verified=True,
        settings={},
        created_at=now,
        last_seen_at=now,
    )
    session.add(row)
    session.commit()
    return row


def _run(session, *args: str) -> int:
    return main([*args], sessions=lambda: nullcontext(session), issuer=NEW_ISSUER)


def test_the_old_account_moves_to_the_new_sign_in_user(admin, session, capsys):  # noqa: F811
    start(admin)
    old = session.scalar(select(LearnerRow).where(LearnerRow.oidc_subject == "boss"))
    assert old is not None
    old.two_step_enrolled_at = datetime(2026, 10, 19, tzinfo=UTC)
    fresh_id = _fresh(session).id

    assert _run(session, "boss@example.test") == 0  # a dry run
    assert "1 maps" in capsys.readouterr().out and session.get(LearnerRow, fresh_id)

    assert _run(session, "boss@example.test", "--apply") == 0
    assert session.get(LearnerRow, fresh_id) is None
    session.refresh(old)
    assert (old.oidc_issuer, old.oidc_subject) == (NEW_ISSUER, "new-subject")
    assert ADMIN_GROUP in groups_of(session, old.id) and old.two_step_enrolled_at is None
    owned = session.scalars(select(CurriculumRow).where(CurriculumRow.owner_id == old.id))
    assert len(list(owned)) == 1


def test_nothing_moves_without_exactly_one_fresh_empty_account(admin, session, capsys):  # noqa: F811
    start(admin)
    assert _run(session, "boss@example.test", "--apply") == 1  # not signed in to the new pool
    assert "sign in to the new pool once first" in capsys.readouterr().out

    fresh = _fresh(session)
    old = session.scalar(select(CurriculumRow))
    assert old is not None
    old.owner_id = fresh.id  # something made in the new account already
    session.commit()
    assert _run(session, "boss@example.test", "--apply") == 1
    assert "already has maps" in capsys.readouterr().out
