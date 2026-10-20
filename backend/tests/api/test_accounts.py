"""Accounts: anonymous learners, limits, privacy, signing in, settings (TECH_SPEC D27).

Tokens here are real RS256 JWTs signed with a key made for the test, verified by the same
OidcIdentityProvider the app uses (only the key lookup is replaced).
"""

import time
import uuid

import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

from app.accounts import COOKIE, Learners, OidcIdentityProvider
from app.accounts.email import RecordingEmailSender
from app.accounts.invites import Invites
from app.api.deps import get_settings
from app.main import app
from app.models import CurriculumRow, InviteRow, LearnerRow, SecurityEventRow

from .identity import CLIENT, ISSUER, KEY, signed_in, token
from .test_learning_flow import GOOD, create, lesson, reply, start


def security(session, kind):
    return session.query(SecurityEventRow).filter_by(kind=kind).all()


# --- anonymous learners ---


def test_a_visitor_owns_nothing_until_they_make_a_map(client):
    assert client.get("/api/curricula").json() == []
    assert client.get("/api/me").json()["maps"] == 0

    create(client)
    assert COOKIE in client.cookies  # now an anonymous learner
    me = client.get("/api/me").json()
    assert (me["kind"], me["signed_in"], me["maps"], me["max_maps"]) == ("anonymous", False, 1, 2)


def test_anonymous_learners_may_make_two_maps(client, session):
    create(client)
    create(client)
    response = client.post("/api/curricula", json={"topic": "a third"})
    assert response.status_code == 403
    assert "Create a free account" in response.json()["detail"]
    assert len(security(session, "limit_reached")) == 1


def test_maps_are_private_to_their_learner(client):
    cid = start(client)
    current = lesson(client, cid)

    stranger = TestClient(app)  # another browser: no cookie
    assert stranger.get("/api/curricula").json() == []
    assert stranger.get(f"/api/curricula/{cid}").status_code == 404
    assert stranger.post(f"/api/curricula/{cid}/next").status_code == 404
    assert (
        stranger.post(f"/api/lessons/{current['id']}/reply", json={"message": GOOD}).status_code
        == 404
    )
    assert stranger.delete(f"/api/curricula/{cid}").status_code == 404


# --- signing in ---


def test_signing_in_creates_the_account_and_brings_the_anonymous_maps(accounts, session):
    cid = create(accounts)
    signed_in(accounts)
    me = accounts.post("/api/session").json()
    assert (me["kind"], me["email"], me["maps"], me["max_maps"]) == (
        "account",
        "learner@example.test",
        1,
        20,
    )
    assert COOKIE not in accounts.cookies  # the anonymous learner is part of the account
    assert accounts.get(f"/api/curricula/{cid}").status_code == 200
    assert [len(security(session, k)) for k in ("account_created", "anonymous_merged")] == [1, 1]


def test_maps_from_before_accounts_are_claimed_by_an_operator_not_on_sign_in(
    accounts, session, clock
):
    legacy = session.get(CurriculumRow, uuid.UUID(create(accounts)))
    legacy.owner_id = None  # as if made before accounts existed
    session.commit()

    accounts.cookies.clear()
    signed_in(accounts).post("/api/session")
    assert accounts.get("/api/curricula").json() == []  # review S9: not the first stranger's

    me = accounts.get("/api/me").json()
    account = session.query(LearnerRow).filter_by(email=me["email"]).one()
    assert Learners(session, clock, None).claim_orphans(account.id) == 1  # app.accounts.admin
    assert [c["id"] for c in accounts.get("/api/curricula").json()] == [str(legacy.id)]
    assert len(security(session, "maps_claimed")) == 1


def test_bad_tokens_are_refused_and_logged(accounts, session, clock):
    other_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    bad = {
        "forged": token(key=other_key),
        "expired": token(exp=int(time.time()) - 3600, iat=int(time.time()) - 7200),
        "another app": token(azp="someone-else"),
        "another issuer": token(iss="http://evil.test"),
    }
    for name, value in bad.items():
        response = accounts.get("/api/me", headers={"Authorization": f"Bearer {value}"})
        assert response.status_code == 401, name
    # Logged once a minute at most, so bad tokens can't flood it (review S8). Repeats are
    # counted in memory and written when the minute is over, not per request (S21).
    assert len(security(session, "token_rejected")) == 1
    clock.advance(minutes=2)
    accounts.get("/api/me", headers={"Authorization": f"Bearer {bad['forged']}"})
    first, second = sorted(security(session, "token_rejected"), key=lambda e: e.occurred_at)
    session.refresh(first)
    assert first.details["repeats"] == len(bad) - 1 and "repeats" not in second.details


def test_too_many_bad_tokens_from_one_address_are_turned_away(accounts):
    forged = {"Authorization": f"Bearer {token(key=rsa.generate_private_key(65537, 2048))}"}
    codes = [accounts.get("/api/me", headers=forged).status_code for _ in range(12)]
    assert codes[:10] == [401] * 10 and codes[10:] == [429, 429]  # S21


def test_cognito_style_tokens_name_the_client_in_client_id():
    provider = OidcIdentityProvider(ISSUER, CLIENT, "client_id", keys=KEY.public_key())
    good = token(client_id=CLIENT, token_use="access")
    assert provider.verify(good).subject == "user-1"
    with pytest.raises(Exception, match="access token"):
        provider.verify(token(client_id=CLIENT, token_use="id"))


def test_cognito_emails_come_from_userinfo_remembered_a_while():
    """Cognito access tokens carry no email (TECH_SPEC D41)."""
    calls, now = [], [0.0]

    def userinfo(bearer: str) -> dict:
        calls.append(bearer)
        return {"email": "learner@example.test", "email_verified": "true"}  # strings, sic

    provider = OidcIdentityProvider(
        ISSUER, CLIENT, "client_id", keys=KEY.public_key(), userinfo=userinfo, clock=lambda: now[0]
    )
    bare = token(client_id=CLIENT, email=None)
    identity = provider.verify(bare)
    assert (identity.email, identity.email_verified) == ("learner@example.test", True)
    provider.verify(bare)
    assert len(calls) == 1  # remembered
    now[0] += 3600
    provider.verify(bare)
    assert len(calls) == 2  # looked up again later


# --- settings ---


def test_account_settings_are_saved_and_audit_changes_logged(client, session):
    create(client)
    me = client.put("/api/me/settings", json={"theme": "dark", "audit_level": "full"}).json()
    assert me["settings"] == {"theme": "dark", "audit_level": "full"}
    assert client.get("/api/me").json()["settings"]["theme"] == "dark"
    [change] = security(session, "settings_changed")
    assert change.details["audit_level"] == {"from": "off", "to": "full"}


def test_turning_the_activity_log_down_deletes_what_it_recorded(client, session):
    """GDPR gap assessment G6: withdrawing consent reaches what's already recorded."""
    from datetime import UTC, datetime

    from app.models import AuditEventRow

    create(client)
    client.put("/api/me/settings", json={"audit_level": "full"})
    [change] = security(session, "settings_changed")
    session.add(
        AuditEventRow(
            occurred_at=datetime.now(UTC),
            kind="decision",
            summary="x",
            learner_id=change.learner_id,
        )
    )
    session.commit()

    def recorded() -> int:
        session.expire_all()
        return session.query(AuditEventRow).filter_by(learner_id=change.learner_id).count()

    client.put("/api/me/settings", json={"theme": "dark"})
    assert recorded() == 1  # other settings leave it alone
    client.put("/api/me/settings", json={"audit_level": "standard"})
    assert recorded() == 0


def test_the_audit_trail_records_only_what_the_learner_allows(client, audit_events):
    cid = start(client)  # a new learner: audit off by default
    lesson(client, cid)
    assert audit_events.of_kind("decision") == []

    client.put("/api/me/settings", json={"audit_level": "standard"})
    current = lesson(client, cid)
    reply(client, current["id"], GOOD)
    [result] = audit_events.of_kind("result")
    assert result.data["round"] != [] and GOOD not in str(result.data["round"])  # no text


def test_the_client_config_says_how_to_sign_in(client, monkeypatch):
    from app.config import get_settings

    settings = get_settings()
    monkeypatch.setattr(settings, "auth_provider", "keycloak")
    monkeypatch.setattr(settings, "oidc_issuer", ISSUER)
    monkeypatch.setattr(settings, "oidc_client_id", CLIENT)
    assert client.get("/api/config").json()["auth"] == {
        "provider": "keycloak",
        "authority": ISSUER,
        "client_id": CLIENT,
        "logout_url": None,
        "sign_in_url": None,
        "two_step": False,
    }


# --- admins and proven emails (TECH_SPEC D38) ---


def test_admin_email_becomes_admin_once_the_provider_vouches_for_it(accounts, monkeypatch):
    monkeypatch.setattr(get_settings(), "admin_email", "Boss@Example.test")
    accounts.headers["Authorization"] = f"Bearer {token('boss', 'boss@example.test')}"
    assert accounts.get("/api/me").json()["is_admin"] is False  # not proven yet

    proven = token("boss", "boss@example.test", email_verified=True)
    accounts.headers["Authorization"] = f"Bearer {proven}"
    me = accounts.get("/api/me").json()
    assert me["email_verified"] and me["is_admin"]


def test_an_email_is_proven_by_the_link_the_app_sends(accounts, mailbox, monkeypatch, session):
    monkeypatch.setattr(get_settings(), "admin_email", "learner@example.test")
    signed_in(accounts)
    assert accounts.post("/api/me/verify-email").status_code == 202
    accounts.post("/api/me/verify-email")  # moments later: no second email
    [(to, _subject, body)] = mailbox.sent
    assert to == "learner@example.test"
    link_token = body.split("token=")[1].split()[0]

    assert accounts.post("/api/verify-email", json={"token": link_token}).status_code == 204
    me = accounts.get("/api/me").json()
    assert me["email_verified"] and me["is_admin"]  # ADMIN_EMAIL, now proven
    assert accounts.post("/api/verify-email", json={"token": link_token}).status_code == 400
    assert len(security(session, "admin_granted")) == 1


def test_a_link_for_an_old_email_proves_nothing(accounts, mailbox):
    signed_in(accounts)
    accounts.post("/api/me/verify-email")
    link_token = mailbox.sent[0][2].split("token=")[1].split()[0]
    accounts.headers["Authorization"] = f"Bearer {token(email='changed@example.test')}"
    accounts.get("/api/me")  # the provider now says another email
    assert accounts.post("/api/verify-email", json={"token": link_token}).status_code == 400


# --- invite only (TECH_SPEC D38) ---


@pytest.fixture
def invite_only(monkeypatch):
    monkeypatch.setattr(get_settings(), "invite_only", True)


def test_invite_only_turns_away_visitors_before_making_a_learner(client, session, invite_only):
    response = client.post("/api/curricula", json={"topic": "anything"})
    assert response.status_code == 403 and response.json()["code"] == "invite_only"
    assert COOKIE not in client.cookies  # no anonymous learner was made
    me = client.get("/api/me").json()
    assert (me["invite_only"], me["may_use"]) == (True, False)
    assert client.post("/api/feedback", json={"text": "hi", "page": "/"}).status_code == 201


def test_an_invited_email_gets_in_once_it_is_proven(accounts, session, clock, invite_only):
    Invites(session, clock, RecordingEmailSender(), "http://app", "T").add(
        "Learner@Example.test", None
    )
    signed_in(accounts)  # the token doesn't vouch for the email yet
    assert accounts.get("/api/curricula").status_code == 403
    assert accounts.get("/api/me").json()["may_use"] is False

    accounts.headers["Authorization"] = f"Bearer {token(email_verified=True)}"
    assert accounts.get("/api/me").json()["may_use"] is True
    assert accounts.get("/api/curricula").status_code == 200
    # D51: the invite is used up; the account is let in from now on.
    assert session.query(InviteRow).count() == 0
    assert accounts.get("/api/me").json()["may_use"] is True
    assert accounts.get("/api/curricula").status_code == 200


def test_invites_are_emailed_and_can_be_revoked(session, clock):
    mail = RecordingEmailSender()
    invites = Invites(session, clock, mail, "http://app", "TestApp")
    invites.add("friend@example.test", None)
    assert mail.sent[0][0] == "friend@example.test" and "http://app" in mail.sent[0][2]
    assert invites.is_invited("FRIEND@example.test")
    invites.revoke("friend@example.test", None)
    assert not invites.is_invited("friend@example.test")


def test_unused_invites_lapse_and_inviting_again_renews_them(session, clock):
    """TECH_SPEC D50: two weeks to take one up."""
    invites = Invites(session, clock, RecordingEmailSender(), "http://app", "T")
    invites.add("late@example.test", None)
    [late] = invites.list()
    assert late.expires_at > clock.now

    clock.advance(days=15)
    assert not invites.is_invited("late@example.test")
    invites.add("late@example.test", None, send=False)
    assert invites.is_invited("late@example.test")


def test_accounts_let_in_may_sign_up_again_unless_locked(session, clock):
    """D61: after a rebuilt sign-in pool, accounts let in create their sign-in again."""
    invites = Invites(session, clock, RecordingEmailSender(), "http://app", "T")
    now = clock()
    for email, admitted, locked in (
        ("in@example.test", now, None),
        ("out@example.test", None, None),
        ("locked@example.test", now, now),
    ):
        session.add(
            LearnerRow(
                kind="account",
                email=email,
                admitted_at=admitted,
                locked_at=locked,
                settings={},
                created_at=now,
                last_seen_at=now,
            )
        )
    session.commit()
    assert invites.may_sign_up("IN@example.test")
    assert not invites.may_sign_up("out@example.test")
    assert not invites.may_sign_up("locked@example.test")


def test_feedback_needs_an_account_when_accounts_exist(accounts):
    """TECH_SPEC D40: no anonymous notes once sign-in is available."""
    note = {"text": "hi", "page": "/"}
    response = accounts.post("/api/feedback", json=note)
    assert response.status_code == 401 and response.json()["code"] == "sign_in_first"
    assert signed_in(accounts).post("/api/feedback", json=note).status_code == 201


# --- the learner's own security log (TECH_SPEC D52) ---

FIREFOX = "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:140.0) Gecko/20100101 Firefox/140.0"


def test_learners_see_their_own_security_log_with_where_they_signed_in(accounts):
    signed_in(accounts).post("/api/session", headers={"User-Agent": FIREFOX})
    accounts.put("/api/me/settings", json={"audit_level": "standard"})

    log = accounts.get("/api/me/security").json()
    assert [entry["kind"] for entry in log] == [
        "settings_changed",
        "signed_in",
        "account_created",
    ]
    assert log[0]["description"] == "Activity log changed from Off to Anonymous"
    assert log[1]["description"] == "Signed in from testclient (Firefox on Windows)"

    signed_in(accounts, subject="someone-else").post("/api/session")
    assert [e["kind"] for e in accounts.get("/api/me/security").json()] == [
        "signed_in",
        "account_created",
    ]  # only their own


def test_the_security_log_is_for_accounts(client):
    assert client.get("/api/me/security").status_code == 401


def test_devices_are_named_roughly():
    from app.accounts.security import device_of

    assert device_of(FIREFOX) == "Firefox on Windows"
    safari = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) Version/18.0 Safari/604.1"
    assert device_of(safari) == "Safari on iPhone"
    edge = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) Chrome/140.0 Safari/537.36 Edg/140.0"
    assert device_of(edge) == "Edge on macOS"
    assert device_of(None) == "a browser"


def test_learners_download_everything_held_about_them(accounts):
    """D52, GDPR articles 15 and 20."""
    from .test_learning_flow import start

    signed_in(accounts).post("/api/session")
    start(accounts)
    accounts.post("/api/feedback", json={"text": "hello", "page": "/", "context_level": "full"})

    data = accounts.get("/api/me/export").json()
    assert data["account"]["email"] == "learner@example.test"
    assert "anonymous_token_hash" not in data["account"]
    [course] = data["maps"]
    assert course["topic"] and course["concepts"] and "lessons" in course
    assert [note["text"] for note in data["feedback"]] == ["hello"]
    assert {e["kind"] for e in data["security_log"]} >= {"account_created", "signed_in"}

    signed_in(accounts, subject="someone-else")
    assert accounts.get("/api/me/export").json()["maps"] == []  # only their own
