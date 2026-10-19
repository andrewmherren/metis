"""Sharing a course (TECH_SPEC D60)."""

from app.models import CourseShareRow, InviteRow

from .identity import token
from .test_admin import _account, admin  # noqa: F401 (fixture)
from .test_learning_flow import start


def _as(client, subject, email):
    client.headers["Authorization"] = f"Bearer {token(subject, email, email_verified=True)}"


def test_a_shared_course_is_accepted_as_an_independent_draft_copy(accounts, mailbox):
    _as(accounts, "sharer", "sharer@example.test")
    cid = start(accounts)
    original = accounts.get(f"/api/curricula/{cid}").json()
    _as(accounts, "friend", "friend@example.test")
    accounts.get("/api/me")  # the friend has an account

    _as(accounts, "sharer", "sharer@example.test")
    share = accounts.post(f"/api/curricula/{cid}/shares", json={"email": "Friend@Example.test"})
    assert share.status_code == 201 and share.json()["email"] == "friend@example.test"
    assert [s["email"] for s in accounts.get(f"/api/curricula/{cid}/shares").json()] == [
        "friend@example.test"
    ]
    assert mailbox.sent[-1][0] == "friend@example.test"  # a notice: they have an account
    refused = accounts.post(f"/api/curricula/{cid}/shares", json={"email": "sharer@example.test"})
    assert refused.json()["code"] == "share_with_yourself"

    _as(accounts, "friend", "friend@example.test")
    [offer] = accounts.get("/api/shares").json()
    assert offer["from_email"] == "sharer@example.test" and offer["ideas"] > 0
    copy = accounts.post(f"/api/shares/{offer['id']}/accept").json()
    assert copy["id"] != cid and copy["status"] == "draft"
    mine = accounts.get(f"/api/curricula/{copy['id']}").json()
    assert [c["key"] for c in mine["concepts"]] == [c["key"] for c in original["concepts"]]
    assert all(c["status"] != "passed" for c in mine["concepts"])
    assert accounts.get("/api/shares").json() == []
    assert accounts.post(f"/api/shares/{offer['id']}/accept").status_code == 404

    # Independent: deleting the copy leaves the original.
    accounts.delete(f"/api/curricula/{copy['id']}")
    _as(accounts, "sharer", "sharer@example.test")
    assert accounts.get(f"/api/curricula/{cid}").status_code == 200


def test_new_addresses_are_invited_only_by_those_with_the_invites_feature(
    admin,  # noqa: F811
    accounts,
    session,
):
    cid = start(admin)
    admin.post(f"/api/curricula/{cid}/shares", json={"email": "newcomer@example.test"})
    invite = session.get(InviteRow, "newcomer@example.test")
    assert invite is not None  # the admin group has the invites feature by default

    boss = accounts.headers["Authorization"]
    _account(accounts, "member", "member@example.test")
    own = start(accounts)
    shared = accounts.post(f"/api/curricula/{own}/shares", json={"email": "stranger@example.test"})
    assert shared.status_code == 201  # the same answer: nothing says who has an account
    assert session.get(InviteRow, "stranger@example.test") is None  # but no invite
    assert session.query(CourseShareRow).filter_by(to_email="stranger@example.test").count() == 1
    accounts.headers["Authorization"] = boss


def test_offers_are_declined_or_withdrawn_and_only_their_people_see_them(accounts):
    _as(accounts, "sharer", "sharer@example.test")
    cid = start(accounts)
    first = accounts.post(f"/api/curricula/{cid}/shares", json={"email": "a@example.test"}).json()
    second = accounts.post(f"/api/curricula/{cid}/shares", json={"email": "b@example.test"}).json()

    _as(accounts, "nosy", "nosy@example.test")
    assert accounts.get("/api/shares").json() == []
    assert accounts.post(f"/api/shares/{first['id']}/accept").status_code == 404
    assert accounts.delete(f"/api/shares/{first['id']}").status_code == 404  # not theirs

    _as(accounts, "a", "a@example.test")
    assert accounts.post(f"/api/shares/{first['id']}/decline").status_code == 204
    _as(accounts, "sharer", "sharer@example.test")
    assert accounts.delete(f"/api/shares/{second['id']}").status_code == 204
    assert accounts.get(f"/api/curricula/{cid}/shares").json() == []
    _as(accounts, "b", "b@example.test")
    assert accounts.get("/api/shares").json() == []


def test_sharing_needs_an_account(client):
    cid = start(client)
    refused = client.post(f"/api/curricula/{cid}/shares", json={"email": "x@example.test"})
    assert refused.status_code == 401
