"""The admin dashboard's API (TECH_SPEC D38)."""

import uuid

import pytest

from app.api.deps import get_settings
from app.models import SecurityEventRow

from .identity import signed_in, token
from .test_learning_flow import start


@pytest.fixture
def admin(accounts, monkeypatch):
    """The client, signed in as the ADMIN_EMAIL account with a proven email."""
    monkeypatch.setattr(get_settings(), "admin_email", "boss@example.test")
    accounts.headers["Authorization"] = (
        f"Bearer {token('boss', 'boss@example.test', email_verified=True)}"
    )
    assert accounts.get("/api/me").json()["is_admin"]
    return accounts


ROUTES = [
    ("get", "/api/admin/settings"),
    ("put", "/api/admin/settings"),
    ("get", "/api/admin/usage"),
    ("get", "/api/admin/invites"),
    ("post", "/api/admin/invites"),
    ("get", "/api/admin/feedback"),
    ("get", "/api/admin/feedback/senders"),
    ("get", "/api/admin/secrets"),
    ("put", "/api/admin/secrets/anthropic_api_key"),
]


@pytest.mark.parametrize(("method", "path"), ROUTES)
def test_only_admins_get_in(accounts, method, path):
    signed_in(accounts)  # an ordinary account
    body = {"changes": {}} if method == "put" else {"email": "x@example.test"}
    kwargs = {"json": body} if method in ("put", "post") else {}
    response = getattr(accounts, method)(path, **kwargs)
    assert response.status_code == 403 and response.json()["code"] == "admins_only"


def test_settings_change_live_and_reset(admin, client):
    knobs = {k["name"]: k for k in admin.get("/api/admin/settings").json()}
    assert knobs["invite_only"]["value"] is False and not knobs["invite_only"]["overridden"]

    changed = admin.put("/api/admin/settings", json={"changes": {"invite_only": True}}).json()
    assert {k["name"]: k for k in changed}["invite_only"]["overridden"]
    assert admin.get("/api/me").json()["invite_only"] is True

    bad = admin.put("/api/admin/settings", json={"changes": {"daily_budget_usd": "lots"}})
    assert bad.status_code == 422 and bad.json()["code"] == "bad_setting"  # refused
    admin.put("/api/admin/settings", json={"changes": {"invite_only": None}})
    assert admin.get("/api/me").json()["invite_only"] is False


def test_usage_counts_spend_and_activity(admin):
    usage = admin.get("/api/admin/usage?days=7").json()
    assert usage["accounts"] == 1 and usage["days"] == 7
    assert {"by_task", "top_learners", "lessons_finished"} <= set(usage)


def test_invites_are_listed_sent_and_revoked(admin, mailbox):  # noqa: F811
    created = admin.post("/api/admin/invites", json={"email": "Friend@Example.test"})
    assert created.status_code == 201 and created.json()["sent_at"]
    assert [i["email"] for i in admin.get("/api/admin/invites").json()] == ["friend@example.test"]
    assert mailbox.sent[0][0] == "friend@example.test"
    assert admin.delete("/api/admin/invites/friend@example.test").status_code == 204
    assert admin.get("/api/admin/invites").json() == []


def test_feedback_is_reviewed_in_order_filtered_and_resolved(admin, client):
    cid = start(admin)
    for text, level in [("first", "full"), ("second", "none")]:
        note = {"text": text, "page": "/", "context_level": level, "curriculum_id": cid}
        admin.post("/api/feedback", json=note)

    notes = admin.get("/api/admin/feedback").json()
    assert [n["text"] for n in notes] == ["first", "second"]  # oldest first
    [sender] = admin.get("/api/admin/feedback/senders").json()
    assert sender["email"] == "boss@example.test" and sender["notes"] == 1
    mine = admin.get(f"/api/admin/feedback?learner_id={sender['learner_id']}").json()
    assert [n["text"] for n in mine] == ["first"]
    nameless = admin.get("/api/admin/feedback?anonymous_only=true").json()
    assert [n["text"] for n in nameless] == ["second"]

    first = notes[0]["id"]
    assert isinstance(admin.get(f"/api/admin/feedback/{first}/timeline").json(), list)
    done = admin.put(f"/api/admin/feedback/{first}/resolved", json={"resolved": True}).json()
    assert done["resolved"]
    assert [n["text"] for n in admin.get("/api/admin/feedback").json()] == ["second"]
    assert admin.put("/api/admin/feedback/999999/resolved", json={}).status_code == 404


KEY = "sk-test-0123456789abcdefWXYZ"


def test_model_keys_are_write_only_encrypted_and_used(admin, session):
    from sqlalchemy import select

    from app.api.deps import get_runtime
    from app.models import AppSecretRow

    saved = admin.put("/api/admin/secrets/anthropic_api_key", json={"value": f" {KEY} "})
    assert saved.status_code == 200 and KEY not in saved.text  # never sent back
    anthropic = {s["name"]: s for s in saved.json()}["anthropic_api_key"]
    assert (anthropic["source"], anthropic["hint"]) == ("dashboard", "…WXYZ")

    stored = session.scalar(select(AppSecretRow))
    assert stored is not None and KEY not in stored.ciphertext  # encrypted at rest
    key = get_runtime().latest().anthropic_api_key
    assert key is not None and key.get_secret_value() == KEY  # in use

    bad = admin.put("/api/admin/secrets/anthropic_api_key", json={"value": "short"})
    assert bad.status_code == 422 and bad.json()["code"] == "bad_setting"
    unknown = admin.put("/api/admin/secrets/database_url", json={"value": KEY})
    assert unknown.status_code == 422

    removed = admin.delete("/api/admin/secrets/anthropic_api_key").json()
    assert {s["name"]: s for s in removed}["anthropic_api_key"]["source"] != "dashboard"
    assert session.scalar(select(AppSecretRow)) is None


def test_switching_provider_needs_its_models_named(admin):
    to_openai = {"changes": {"llm_provider": "openai"}}
    refused = admin.put("/api/admin/settings", json=to_openai)
    assert refused.status_code == 422 and "SMART_MODEL" in refused.json()["detail"]
    named = {"changes": {"llm_provider": "openai", "smart_model": "gpt-test"}}
    assert admin.put("/api/admin/settings", json=named).status_code == 200


# --- users (TECH_SPEC D45) ---


class FakeDirectory:
    def __init__(self) -> None:
        self.removed: list[str] = []

    def remove(self, subject: str) -> bool:
        self.removed.append(subject)
        return True


@pytest.fixture
def directory():
    from app.api.deps import get_directory
    from app.main import app

    fake = FakeDirectory()
    app.dependency_overrides[get_directory] = lambda: fake
    yield fake
    app.dependency_overrides.pop(get_directory, None)


def _account(accounts, subject, email):
    accounts.headers["Authorization"] = f"Bearer {token(subject, email, email_verified=True)}"
    accounts.get("/api/me")


def test_users_are_searched_paged_and_filtered(admin, accounts, monkeypatch):
    from app.admin import service

    monkeypatch.setattr(service, "USERS_PER_PAGE", 2)
    boss = accounts.headers["Authorization"]
    for n in range(3):
        _account(accounts, f"friend-{n}", f"friend{n}@example.test")
    accounts.headers["Authorization"] = boss

    first = admin.get("/api/admin/users").json()
    assert first["total"] == 4 and len(first["users"]) == 2 and first["page_size"] == 2
    found = admin.get("/api/admin/users?query=FRIEND1").json()
    assert [u["email"] for u in found["users"]] == ["friend1@example.test"]
    assert admin.get("/api/admin/users?query=100%25").json()["total"] == 0  # % is literal
    admins = admin.get("/api/admin/users?admins_only=true").json()
    assert [u["email"] for u in admins["users"]] == ["boss@example.test"]


def test_admins_are_made_and_unmade_but_not_yourself(admin, accounts, session):
    boss = accounts.headers["Authorization"]
    _account(accounts, "friend", "friend@example.test")
    accounts.headers["Authorization"] = boss
    [friend] = admin.get("/api/admin/users?query=friend").json()["users"]
    [me] = admin.get("/api/admin/users?query=boss").json()["users"]

    made = admin.put(f"/api/admin/users/{friend['id']}/admin", json={"admin": True})
    assert made.status_code == 200 and made.json()["is_admin"]
    unmade = admin.put(f"/api/admin/users/{friend['id']}/admin", json={"admin": False}).json()
    assert not unmade["is_admin"]
    yourself = admin.put(f"/api/admin/users/{me['id']}/admin", json={"admin": False})
    assert yourself.status_code == 422
    assert {"admin_granted", "admin_revoked"} <= {
        e.kind for e in session.query(SecurityEventRow).all()
    }


def test_deleting_a_user_removes_their_data_sign_in_and_invite(admin, accounts, directory, session):
    from app.models import CurriculumRow, InviteRow, LearnerRow

    admin.post("/api/admin/invites", json={"email": "friend@example.test", "send": False})
    boss = accounts.headers["Authorization"]
    _account(accounts, "friend", "friend@example.test")
    start(accounts)  # the friend makes a map
    accounts.headers["Authorization"] = boss
    [friend] = admin.get("/api/admin/users?query=friend").json()["users"]
    assert friend["maps"] == 1

    assert admin.delete(f"/api/admin/users/{friend['id']}").status_code == 204
    assert directory.removed == ["friend"]  # their Cognito account, by subject
    assert session.get(LearnerRow, uuid.UUID(friend["id"])) is None
    assert session.query(CurriculumRow).filter_by(owner_id=uuid.UUID(friend["id"])).count() == 0
    assert session.get(InviteRow, "friend@example.test") is None
    assert admin.delete(f"/api/admin/users/{friend['id']}").status_code == 404


# --- the sign-up check Cognito asks (TECH_SPEC D45) ---


def test_sign_up_is_only_for_the_invited_while_invite_only(admin, client, monkeypatch):
    from pydantic import SecretStr

    monkeypatch.setattr(get_settings(), "internal_secret", SecretStr("s3cret"))
    check = "/api/internal/sign-up-check"
    ours = {"X-Internal-Secret": "s3cret"}

    def allowed(email):
        return client.post(check, json={"email": email}, headers=ours).json()["allowed"]

    assert client.post(check, json={"email": "a@b.test"}).status_code == 404  # no secret
    wrong = client.post(check, json={"email": "a@b.test"}, headers={"X-Internal-Secret": "x"})
    assert wrong.status_code == 404
    assert allowed("stranger@example.test")  # not invite only: anyone
    admin.put("/api/admin/settings", json={"changes": {"invite_only": True}})
    admin.post("/api/admin/invites", json={"email": "friend@example.test", "send": False})
    assert not allowed("stranger@example.test")
    assert allowed("Friend@Example.test")
    assert allowed("boss@example.test")  # ADMIN_EMAIL


def test_cognito_accounts_are_signed_out_then_deleted():
    from app.accounts.directory import CognitoDirectory

    class Missing(Exception):
        pass

    class FakeCognito:
        class exceptions:  # noqa: N801 (boto3's shape)
            UserNotFoundException = Missing

        def __init__(self) -> None:
            self.calls: list[tuple[str, str]] = []

        def admin_user_global_sign_out(self, UserPoolId, Username):  # noqa: N803
            if Username == "gone":
                raise Missing
            self.calls.append(("sign_out", Username))

        def admin_delete_user(self, UserPoolId, Username):  # noqa: N803
            self.calls.append(("delete", Username))

    cognito = FakeCognito()
    directory = CognitoDirectory("pool", cognito)
    assert directory.remove("sub-1") and cognito.calls == [
        ("sign_out", "sub-1"),
        ("delete", "sub-1"),
    ]
    assert directory.remove("gone") is False


class RefusingMailer:
    """SES in its sandbox: every address refused."""

    def send(self, to, subject, body):
        from app.accounts.email import EmailNotSent

        raise EmailNotSent("554 Message rejected: Email address is not verified.")


def test_a_refused_invite_email_keeps_the_invite_and_says_so(admin, mailbox):  # noqa: F811
    from app.api.deps import get_mailer
    from app.main import app

    app.dependency_overrides[get_mailer] = lambda: RefusingMailer()
    refused = admin.post("/api/admin/invites", json={"email": "friend@example.test"})
    assert refused.status_code == 201
    assert refused.json()["send_failed"] and refused.json()["sent_at"] is None

    app.dependency_overrides[get_mailer] = lambda: mailbox  # SES out of the sandbox
    resent = admin.post("/api/admin/invites", json={"email": "friend@example.test"}).json()
    assert not resent["send_failed"] and resent["sent_at"]
    assert len(admin.get("/api/admin/invites").json()) == 1  # one invite, sent the second time


def test_a_refused_confirmation_email_is_a_clear_error(accounts):
    from app.api.deps import get_mailer
    from app.main import app

    app.dependency_overrides[get_mailer] = lambda: RefusingMailer()
    signed_in(accounts)
    refused = accounts.post("/api/me/verify-email")
    assert refused.status_code == 400 and refused.json()["code"] == "email_not_sent"


def test_feedback_exports_as_one_markdown_file_with_timelines(admin, client):
    cid = start(admin)
    note = {
        "text": "The map\nlooked odd",
        "page": "/",
        "context_level": "full",
        "curriculum_id": cid,
    }
    admin.post("/api/feedback", json=note)
    admin.post("/api/feedback", json={**note, "text": "fine", "context_level": "none"})

    export = admin.get("/api/admin/feedback/export").json()
    assert export["filename"].startswith("feedback-") and export["filename"].endswith(".md")
    md = export["markdown"]
    assert md.startswith("# ") and "2 notes" in md and "open only" in md
    assert "> The map\n> looked odd" in md  # the note's own words, line by line
    assert "### Before it" in md and md.count("## Note ") == 2
    assert "boss@example.test" in md  # full context names its sender (D29)


def test_only_admins_export_feedback(accounts):
    signed_in(accounts)
    refused = accounts.get("/api/admin/feedback/export")
    assert refused.status_code == 403
