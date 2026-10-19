"""Sending email: invites and email verification (TECH_SPEC D38).

Behind an interface like the other outside services. `SmtpEmailSender` speaks plain SMTP,
which covers both ends: Mailpit in development (a container that catches every message and
shows it at http://localhost:8025, so nothing is really sent) and Amazon SES in production
(SES has an SMTP endpoint; only the settings differ).
"""

import logging
import smtplib
from dataclasses import dataclass, field
from email.message import EmailMessage
from typing import Protocol

from app.config import Settings

logger = logging.getLogger(__name__)


class EmailNotSent(Exception):
    """The mail server refused the message or couldn't be reached. For example, SES in its
    sandbox refuses any address that isn't verified."""


class EmailSender(Protocol):
    def send(self, to: str, subject: str, body: str) -> None:
        """Send a plain-text message; EmailNotSent if it couldn't be handed over."""
        ...


class SmtpEmailSender:
    def __init__(
        self,
        host: str,
        port: int,
        sender: str,
        username: str = "",
        password: str = "",
        starttls: bool = False,
    ) -> None:
        self._host, self._port, self._sender = host, port, sender
        self._username, self._password, self._starttls = username, password, starttls

    def send(self, to: str, subject: str, body: str) -> None:
        message = EmailMessage()
        message["From"], message["To"], message["Subject"] = self._sender, to, subject
        message.set_content(body)
        try:
            with smtplib.SMTP(self._host, self._port, timeout=10) as smtp:
                if self._starttls:
                    smtp.starttls()
                if self._username:
                    smtp.login(self._username, self._password)
                smtp.send_message(message)
        except (smtplib.SMTPException, OSError) as exc:
            # The server's reason goes to the log; the address doesn't (it's personal).
            logger.warning("Email %r not sent: %s", subject, exc)
            raise EmailNotSent(str(exc)) from exc


class LoggedEmailSender:
    """No mail server configured: the message only goes to the log (subject and recipient,
    never the body, which holds a sign-in link)."""

    def send(self, to: str, subject: str, body: str) -> None:
        logger.warning("No SMTP_HOST set: not sending %r to %s", subject, to)


@dataclass
class RecordingEmailSender:
    """Tests: keeps what was sent."""

    sent: list[tuple[str, str, str]] = field(default_factory=list)

    def send(self, to: str, subject: str, body: str) -> None:
        self.sent.append((to, subject, body))


def email_sender(settings: Settings) -> EmailSender:
    if not settings.smtp_host:
        return LoggedEmailSender()
    password = settings.smtp_password.get_secret_value() if settings.smtp_password else ""
    return SmtpEmailSender(
        settings.smtp_host,
        settings.smtp_port,
        settings.email_from,
        settings.smtp_username,
        password,
        settings.smtp_starttls,
    )
