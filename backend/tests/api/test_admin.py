"""The admin dashboard's API (TECH_SPEC D38)."""

import pytest

from app.api.deps import get_settings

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
