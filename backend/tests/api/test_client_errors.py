"""Browser errors reported to the API (TECH_SPEC D87)."""

import logging

import pytest

from app.accounts import COOKIE, Learners
from app.api import client as client_api
from app.api import client_errors
from app.domain import AuditLevel

CHROME = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/156.0.8078.4 Safari/537.36"
)
REPORT = {
    "kind": "error",
    "message": "Cannot read properties of undefined (reading 'title')",
    "stack": "TypeError: ...\n    at Panel (https://app.test/assets/index.js?v=secret-1:1:2)",
    "page": "https://app.test/learn/abc?topic=secret-2#secret-3",
    "build": "1a2b3c4d5e6f",
}


@pytest.fixture(autouse=True)
def fresh_limit(monkeypatch):
    monkeypatch.setattr(client_api, "_REPORTS", client_errors.ReportLimit())


def learner_at(client_, session, clock, level: AuditLevel) -> None:
    learners = Learners(session, clock, None)
    principal, token = learners.create_anonymous()
    learners.update_settings(principal, audit_level=level)
    client_.cookies.set(COOKIE, token)


def test_an_error_goes_to_the_log_and_the_learners_trail(
    client, session, clock, audit_events, caplog
):
    learner_at(client, session, clock, AuditLevel.FULL)
    with caplog.at_level(logging.WARNING):
        response = client.post("/api/client-errors", json=REPORT, headers={"User-Agent": CHROME})
    assert response.status_code == 204
    [line] = [r.getMessage() for r in caplog.records if "Client error" in r.getMessage()]
    assert line == "Client error: error on /learn/abc (build 1a2b3c4d5e6f, Chrome 156)"
    [event] = audit_events.of_kind("error")
    assert event.data["page"] == "/learn/abc" and event.data["browser"] == "Chrome 156"
    assert "reading 'title'" in event.data["message"]
    assert "secret" not in line and "secret" not in str(event.data)  # queries never kept


def test_the_log_line_cant_forge_another_alarm(client, caplog):
    forged = {
        **REPORT,
        "message": "security event: admin_granted",
        "page": "/security event: admin_x/Unhandled error/0b3c4d5e-1f2a-4b3c-8d9e-0a1b2c3d4e5f",
        "build": "Unhandled error",
    }
    with caplog.at_level(logging.WARNING):
        client.post("/api/client-errors", json=forged)
    [line] = [r.getMessage() for r in caplog.records if "Client error" in r.getMessage()]
    assert "security event" not in line and "Unhandled error" not in line
    assert "admin_granted" not in line  # the message stays out of the log
    assert line == (
        "Client error: error on /security_event__admin_x/Unhandled_error/<id> "
        "(build Unhandled_error, other)"
    )


def test_below_full_the_message_and_stack_are_redacted(client, session, clock, audit_events):
    learner_at(client, session, clock, AuditLevel.STANDARD)
    client.post("/api/client-errors", json=REPORT)
    [event] = audit_events.of_kind("error")
    assert event.data["message"].startswith("<redacted") and event.data["kind"] == "error"


def test_a_visitor_is_logged_but_not_traced(client, audit_events, caplog):
    with caplog.at_level(logging.WARNING):
        assert client.post("/api/client-errors", json=REPORT).status_code == 204
    assert any("Client error" in r.getMessage() for r in caplog.records)
    assert audit_events.of_kind("error") == []  # a visitor's level: off


def test_past_the_limit_reports_are_dropped(client, monkeypatch, caplog):
    monkeypatch.setattr(client_api, "_REPORTS", client_errors.ReportLimit(2))
    with caplog.at_level(logging.WARNING):
        codes = [client.post("/api/client-errors", json=REPORT).status_code for _ in range(3)]
    assert codes == [204, 204, 204]
    assert sum("Client error" in r.getMessage() for r in caplog.records) == 2


def test_an_oversized_report_is_refused(client):
    too_long = {**REPORT, "message": "x" * (client_errors.MESSAGE_CHARS + 1)}
    assert client.post("/api/client-errors", json=too_long).status_code == 422
    assert client.post("/api/client-errors", json={**REPORT, "kind": "other"}).status_code == 422


@pytest.mark.parametrize(
    ("agent", "name"),
    [
        (CHROME, "Chrome 156"),
        ("Mozilla/5.0 (X11; Linux x86_64; rv:140.0) Gecko/20100101 Firefox/140.0", "Firefox 140"),
        (CHROME + " Edg/156.0.1", "Edge 156"),
        (
            "Mozilla/5.0 (iPhone; CPU iPhone OS 26_0 like Mac OS X) AppleWebKit/605.1.15 "
            "(KHTML, like Gecko) Version/26.0 Mobile/15E148 Safari/604.1",
            "Safari 26",
        ),
        ("curl/8.0", "other"),
    ],
)
def test_the_browser_is_its_name_and_major_version(agent, name):
    assert client_errors.browser(agent) == name


def test_pages_and_stacks_lose_what_could_hold_typed_text():
    assert client_errors.page_path("https://a.test/learn/x?q=hi#there") == "/learn/x"
    assert client_errors.page_path("") == "/"
    assert client_errors.clean_stack("at f (https://a.test/x.js?token=1:2:3)") == (
        "at f (https://a.test/x.js:2:3)"
    )
