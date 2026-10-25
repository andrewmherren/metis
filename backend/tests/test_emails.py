"""The app's emails (TECH_SPEC D74): one design, plain text and HTML, nothing unescaped."""

import smtplib
import uuid

import pytest

from app.accounts.email import RecordingEmailSender, SmtpEmailSender
from app.accounts.emails import Button, compose
from app.accounts.invites import Invites

APP, URL = "Metis", "https://metis.example.com"


def email(**overrides):
    fields = {
        "subject": "Hello",
        "heading": "Hello",
        "paragraphs": ["First line\nsecond line", "Another paragraph"],
        "button": Button("Join Metis", URL),
        "footnote": "Ignore this if it wasn't you.",
    }
    return compose(APP, URL, **(fields | overrides))


def test_the_text_version_reads_on_its_own():
    text = email().text
    assert text.startswith("Hello\n\nFirst line\nsecond line\n\nAnother paragraph")
    assert f"Join Metis: {URL}" in text
    assert text.endswith("Ignore this if it wasn't you.")


def test_the_html_version_has_the_design_the_image_and_the_button():
    html = email().html
    assert html.startswith("<!doctype html>")
    assert f'src="{URL}/email/brain.jpg"' in html
    assert f'href="{URL}"' in html and ">Join Metis</a>" in html
    assert "First line<br>second line" in html
    assert "${" not in html  # every placeholder filled


def test_what_people_wrote_is_escaped():
    html = email(
        heading='<script>alert("x")</script>',
        paragraphs=['A course called "<b>Tea</b> & cake"'],
        button=Button("Go", f'{URL}/?a=1&b="2"'),
    ).html
    assert "<script>" not in html and "<b>Tea</b>" not in html
    assert "&lt;b&gt;Tea&lt;/b&gt; &amp; cake" in html
    assert 'href="https://metis.example.com/?a=1&amp;b=&quot;2&quot;"' in html


def test_a_button_only_links_to_a_web_address():
    with pytest.raises(ValueError):
        email(button=Button("Run", "javascript:alert(1)"))


def test_smtp_sends_both_versions(monkeypatch):
    sent = []

    class FakeSMTP:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def send_message(self, message):
            sent.append(message)

    monkeypatch.setattr(smtplib, "SMTP", FakeSMTP)
    SmtpEmailSender("smtp.test", 25, "no-reply@x.test").send("a@x.test", email())
    [message] = sent
    assert message["Subject"] == "Hello"
    types = [part.get_content_type() for part in message.iter_parts()]
    assert types == ["text/plain", "text/html"]


@pytest.fixture
def invites(session, clock):
    mailbox = RecordingEmailSender()
    return Invites(session, clock, mailbox, URL, APP), mailbox


def test_an_invite_from_a_person_names_them(invites):
    service, mailbox = invites
    service.add_for("friend@x.test", uuid.uuid4(), "drew@x.test")
    [(to, subject, text)] = mailbox.sent
    assert (to, subject) == ("friend@x.test", "drew@x.test invited you to Metis")
    assert "create an account with this email address (friend@x.test)" in text
    assert "drew@x.test invited you" in mailbox.html[0]


def test_an_admins_invite_comes_from_the_app_not_the_admin(invites):
    service, mailbox = invites
    service.add("friend@x.test", uuid.uuid4())
    [(_, subject, text)] = mailbox.sent
    assert subject == "You're invited to Metis"
    assert "@" not in subject and "invited you" not in text


# --- Cognito's code emails (D89) ---


@pytest.mark.parametrize("kind", ["sign_up", "new_email", "password", "sign_in"])
def test_a_code_email_shows_cognitos_placeholder_large_in_the_design(kind):
    from app.accounts.emails import code_email

    email = code_email(APP, URL, kind, "{####}")
    assert "Metis" in email.subject
    assert ">{####}</p>" in email.html and "letter-spacing:6px" in email.html  # the code, large
    assert f'src="{URL}/email/brain.jpg"' in email.html and "${" not in email.html
    assert "{####}" in email.text
    assert len(email.html) < 20_000  # Cognito's limit for a message


def test_there_is_no_code_email_for_an_unknown_kind():
    from app.accounts.emails import code_email

    with pytest.raises(KeyError):
        code_email(APP, URL, "admin_created", "{####}")  # type: ignore[arg-type]
