"""Asking before personal information goes out (TECH_SPEC D62)."""

from datetime import UTC, datetime

import pytest

from app.accounts.features import Feature, set_state
from app.api.deps import get_scanners
from app.main import app
from app.models import CurriculumRow, FeedbackRow, LearnerRow, SecurityEventRow
from app.privacy.guard import Scanners
from app.privacy.scanners import Finding, Kind, PatternScanner

from .identity import signed_in
from .test_learning_flow import lesson, start

EMAIL_TOPIC = "help me email my tutor at jo@example.com"


def checked(session):
    return session.query(SecurityEventRow).filter_by(kind="personal_info_checked").all()


def test_a_topic_with_an_email_is_sent_back_to_ask_first(client, session):
    learners = session.query(LearnerRow).count()
    response = client.post("/api/curricula", json={"topic": EMAIL_TOPIC})

    assert response.status_code == 409
    body = response.json()
    assert body["code"] == "personal_info_found"
    assert body["found"] == {
        "where": "topic",
        "field": "topic",
        "kinds": ["email"],
        "redacted": "help me email my tutor at [email]",
    }
    # Nothing made: no map, and no anonymous learner for each time it's sent back.
    assert session.query(CurriculumRow).count() == 0
    assert session.query(LearnerRow).count() == learners
    assert checked(session) == []  # nothing chosen yet


@pytest.mark.parametrize(
    ("choice", "topic"),
    [("send", EMAIL_TOPIC), ("removed", "help me email my tutor at [email]")],
)
def test_the_learners_answer_comes_back_with_the_text_and_is_recorded(
    client, session, choice, topic
):
    decision = {"choice": choice, "kinds": ["email"]}
    response = client.post("/api/curricula", json={"topic": topic, "personal_info": decision})

    assert response.status_code == 202
    assert session.query(CurriculumRow).one().topic == topic
    [event] = checked(session)
    assert event.details == {"where": "topic", "choice": choice, "kinds": ["email"]}
    assert "jo@example.com" not in str(event.details)  # kinds only, never the text


def test_cancelling_is_recorded_and_shows_in_the_learners_security_log(accounts, session):
    signed_in(accounts)
    response = accounts.post(
        "/api/personal-info/not-sent", json={"where": "advisor", "kinds": ["phone", "email"]}
    )
    assert response.status_code == 204
    [event] = checked(session)
    assert event.details == {"where": "advisor", "choice": "cancel", "kinds": ["email", "phone"]}
    [entry] = accounts.get("/api/me/security").json()[:1]
    assert entry["description"] == (
        "Warned about an email address and a phone number in a message; you didn't send it"
    )


def test_every_way_a_learner_writes_is_checked(client, session):
    cid = start(client)
    current = lesson(client, cid)
    assessment = client.post(f"/api/curricula/{cid}/assessment").json()
    message = "text me on 555-123-4567"
    sends = [
        (f"/api/lessons/{current['id']}/reply", {"message": message}, "lesson"),
        (f"/api/curricula/{cid}/questions", {"question": message}, "question"),
        (f"/api/curricula/{cid}/advisor", {"question": message}, "advisor"),
        (f"/api/assessments/{assessment['id']}/reply", {"message": message}, "assessment"),
        ("/api/feedback", {"text": message, "page": "/"}, "feedback"),
    ]
    for path, body, where in sends:
        response = client.post(path, json=body)
        assert response.status_code == 409, path
        assert response.json()["found"]["where"] == where
        assert response.json()["found"]["redacted"] == "text me on [phone number]"
    assert session.query(FeedbackRow).count() == 0

    sent = client.post(
        "/api/feedback",
        json={
            "text": message,
            "page": "/",
            "personal_info": {"choice": "send", "kinds": ["phone"]},
        },
    )
    assert sent.status_code == 201


# --- the deep check (layer 2), behind its flag ---


class FakeDeep:
    """Finds every capitalized word as a name, like a keen name detector."""

    def __init__(self):
        self.calls = 0

    def scan(self, text):
        self.calls += 1
        found, at = [], 0
        for word in text.split(" "):
            if word[:1].isupper():
                found.append(Finding(Kind.NAME, at, at + len(word)))
            at += len(word) + 1
        return found


@pytest.fixture
def deep():
    scanner = FakeDeep()
    app.dependency_overrides[get_scanners] = lambda: Scanners(PatternScanner(), scanner)
    return scanner


def flag_on(session):
    now = datetime.now(UTC)
    set_state(session, Feature.PERSONAL_INFO_DEEP_CHECK, "everyone", [], None, now)


def test_the_deep_check_runs_only_with_its_flag_which_starts_off(accounts, session, deep):
    signed_in(accounts)
    assert accounts.post("/api/curricula", json={"topic": "letters to Sam"}).status_code == 202
    assert deep.calls == 0  # off for everyone, admins too, until an admin turns it on

    flag_on(session)
    cid = start(accounts)
    response = accounts.post(f"/api/curricula/{cid}/questions", json={"question": "is Sam right"})
    assert response.status_code == 409
    assert response.json()["found"]["kinds"] == ["name"]
    assert deep.calls == 2  # the second topic, then the question


def test_names_the_course_itself_uses_are_not_personal(accounts, session, deep):
    signed_in(accounts)
    flag_on(session)
    cid = start(accounts)  # names in a topic are its subject: never asked about
    current = lesson(accounts, cid)
    title = session.get(CurriculumRow, cid).concepts[0].title.split(" ")[0]

    ok = accounts.post(f"/api/curricula/{cid}/questions", json={"question": f"why {title}"})
    assert ok.status_code == 200
    asked = accounts.post(
        f"/api/lessons/{current['id']}/reply", json={"message": "my friend Priya says so"}
    )
    assert asked.status_code == 409
