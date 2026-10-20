"""Terms, privacy policy and the agreement gate (TECH_SPEC D67)."""

import dataclasses
import re

import pytest

from app.api.deps import get_agreements
from app.legal import agreements as gate
from app.legal.documents import REGISTRY, documents, parse
from app.main import app
from app.models import AgreementRow

from .identity import signed_in
from .test_learning_flow import TOPIC

# The versions in force, whatever they are: a policy edit shouldn't break these tests.
CURRENT = {d.kind: d.version for d in documents() if d.active and d.requires_agreement}


@pytest.fixture
def real_gate(client):
    app.dependency_overrides.pop(get_agreements, None)
    return client


def agree(client, versions=None):
    response = client.post("/api/agreements", json={"versions": versions or CURRENT})
    assert response.status_code == 200, response.json()
    return response.json()


def test_anyone_can_read_the_documents(real_gate):
    listed = {d["kind"]: d for d in real_gate.get("/api/legal").json()}
    assert set(listed) == {"terms", "privacy", "acceptable-use", "storage", "subprocessors"}
    assert listed["terms"]["requires_agreement"] and not listed["storage"]["requires_agreement"]

    terms = real_gate.get("/api/legal/terms").json()
    assert terms["version"] == CURRENT["terms"]
    assert "18 or older" in terms["text"] and "United States" in terms["text"]
    assert not re.search(r"\{\{\w+\}\}", terms["text"])  # every detail filled in
    assert real_gate.get("/api/legal/children").status_code == 404  # inactive: no children yet


def test_a_visitor_agrees_before_their_first_map(real_gate, session):
    me = real_gate.get("/api/me").json()
    assert [d["kind"] for d in me["agreements_needed"]] == ["terms", "privacy"]
    refused = real_gate.post("/api/curricula", json={"topic": TOPIC})
    assert refused.status_code == 403 and refused.json()["code"] == "agreement_needed"

    agreed = agree(real_gate)  # makes them an anonymous learner, cookie and all
    assert {a["context"] for a in agreed} == {"first_use"}
    assert real_gate.get("/api/me").json()["agreements_needed"] == []
    assert real_gate.post("/api/curricula", json={"topic": TOPIC}).status_code == 202
    [row, _] = session.query(AgreementRow).order_by(AgreementRow.document).all()
    assert row.digest == next(d.digest for d in documents() if d.kind == "privacy")


def test_agreeing_to_a_version_no_longer_current_is_refused(real_gate):
    response = real_gate.post("/api/agreements", json={"versions": {"terms": "2020-01-01"}})
    assert response.status_code == 409 and response.json()["code"] == "agreement_out_of_date"
    unknown = real_gate.post("/api/agreements", json={"versions": {"children": "2026-10-20"}})
    assert unknown.status_code == 409  # not something anyone can agree to yet


def changed(monkeypatch, *, version: str, agree_from: str):
    """The terms as if edited: a new version, and maybe a new agree_from (material)."""
    docs = tuple(
        dataclasses.replace(d, version=version, agree_from=agree_from) if d.kind == "terms" else d
        for d in documents()
    )
    monkeypatch.setattr(
        gate, "to_agree", lambda: tuple(d for d in docs if d.active and d.requires_agreement)
    )
    monkeypatch.setattr(
        gate, "document", lambda kind: next((d for d in docs if d.kind == kind), None)
    )


def test_a_material_change_holds_the_app_until_agreed_but_not_their_data(real_gate, monkeypatch):
    agree(real_gate)
    cid = real_gate.post("/api/curricula", json={"topic": TOPIC}).json()["id"]

    changed(monkeypatch, version="2099-12-01", agree_from="2099-12-01")
    me = real_gate.get("/api/me").json()
    assert [(d["kind"], d["version"]) for d in me["agreements_needed"]] == [("terms", "2099-12-01")]
    assert real_gate.get(f"/api/curricula/{cid}").json()["code"] == "agreement_needed"
    # What they agreed to before stays readable.
    assert real_gate.get("/api/me/agreements").json()[0]["version"] in CURRENT.values()

    [again] = agree(real_gate, {"terms": "2099-12-01"})
    assert again["context"] == "update"
    assert real_gate.get(f"/api/curricula/{cid}").status_code == 200


def test_a_small_fix_asks_no_one_again(real_gate, monkeypatch):
    agree(real_gate)
    terms = CURRENT["terms"]
    changed(monkeypatch, version="2099-01-01", agree_from=terms)  # a typo fixed
    assert real_gate.get("/api/me").json()["agreements_needed"] == []


def test_signing_in_brings_a_visitors_agreements_with_their_maps(real_gate, accounts, session):
    agree(real_gate)
    real_gate.post("/api/curricula", json={"topic": TOPIC})
    signed_in(accounts)
    assert accounts.post("/api/session").status_code == 200
    assert accounts.get("/api/me").json()["agreements_needed"] == []
    assert {a["document"] for a in accounts.get("/api/me/agreements").json()} == {
        "terms",
        "privacy",
    }


def test_an_account_agrees_at_first_sign_in(real_gate, accounts):
    signed_in(accounts)
    me = accounts.get("/api/me").json()
    assert me["signed_in"] and len(me["agreements_needed"]) == 2
    assert accounts.get("/api/courses").json()["code"] == "agreement_needed"
    assert accounts.get("/api/me/export").status_code == 200  # their data, always
    agree(accounts)
    assert accounts.get("/api/courses").status_code == 200


# --- the documents themselves ---


def test_every_document_parses_and_agree_from_is_never_after_its_version():
    for entry in REGISTRY:
        assert any(d.kind == entry.kind for d in documents())
    for doc in documents():
        assert doc.agree_from <= doc.version


def test_a_document_without_its_header_is_refused():
    with pytest.raises(ValueError):
        parse("terms", "# Terms\nNo header.", REGISTRY[0])
    with pytest.raises(ValueError):
        parse(
            "terms",
            "---\ntitle: T\nversion: 2026-01-01\nagree_from: 2026-02-01\n---\nx",
            REGISTRY[0],
        )
