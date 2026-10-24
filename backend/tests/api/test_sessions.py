"""How long a sign-in lasts (TECH_SPEC D75)."""

from datetime import UTC, datetime, timedelta

from app.accounts.sessions import sign_in_expired, signed_in_within

from .identity import token
from .test_admin import admin  # noqa: F401 (fixture)

NOW = datetime(2026, 10, 24, 12, tzinfo=UTC)


def test_signed_in_within():
    assert signed_in_within(NOW - timedelta(hours=12), NOW, timedelta(hours=12))
    assert not signed_in_within(NOW - timedelta(hours=12, seconds=1), NOW, timedelta(hours=12))
    assert not signed_in_within(None, NOW, timedelta(hours=12))  # unknown: too long ago


def test_a_sign_in_lasts_two_weeks():
    assert not sign_in_expired(NOW - timedelta(days=14), NOW)
    assert sign_in_expired(NOW - timedelta(days=14, seconds=1), NOW)
    assert not sign_in_expired(None, NOW)  # a token without auth_time isn't refused


def _signed_in_at(client, at: datetime, subject="user-1", email="learner@example.test", **claims):
    bearer = token(subject, email, auth_time=int(at.timestamp()), **claims)
    client.headers["Authorization"] = f"Bearer {bearer}"


def test_a_sign_in_from_over_two_weeks_ago_is_refused(accounts, clock):
    _signed_in_at(accounts, clock.now - timedelta(days=13))
    assert accounts.get("/api/me").status_code == 200

    _signed_in_at(accounts, clock.now - timedelta(days=15))
    refused = accounts.get("/api/me")
    assert refused.status_code == 401 and refused.json()["code"] == "sign_in_expired"


def test_admin_tools_need_a_sign_in_from_the_last_12_hours(admin, clock):  # noqa: F811
    boss = {"subject": "boss", "email": "boss@example.test", "email_verified": True}
    _signed_in_at(admin, clock.now - timedelta(hours=11), **boss)
    assert admin.get("/api/admin/settings").status_code == 200

    _signed_in_at(admin, clock.now - timedelta(hours=13), **boss)
    refused = admin.get("/api/admin/settings")
    assert refused.status_code == 403 and refused.json()["code"] == "admin_sign_in_old"
    assert admin.get("/api/me").json()["is_admin"]  # still an admin, still signed in
