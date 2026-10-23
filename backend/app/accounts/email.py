"""Sending email: invites, shared courses and email verification (TECH_SPEC D38, D74).

Behind an interface like the other outside services. `SmtpEmailSender` speaks plain SMTP,
which covers both ends: Mailpit in development (a container that catches every message and
shows it at http://localhost:8025, so nothing is really sent) and Amazon SES in production
(SES has an SMTP endpoint; only the settings differ).
"""

import logging
import smtplib
import ssl
from dataclasses import dataclass, field
from email.message import EmailMessage
from typing import Protocol

from app.accounts.emails import Email
from app.config import Settings

logger = logging.getLogger(__name__)


class EmailNotSent(Exception):
    """The mail server refused the message or couldn't be reached. For example, SES in its
    sandbox refuses any address that isn't verified."""


class EmailSender(Protocol):
    def send(self, to: str, email: Email) -> None:
        """Send a message, as plain text and HTML (D74); EmailNotSent if it couldn't be
        handed over."""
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

    def send(self, to: str, email: Email) -> None:
        message = EmailMessage()
        message["From"], message["To"], message["Subject"] = self._sender, to, email.subject
        message.set_content(email.text)
        message.add_alternative(email.html, subtype="html")  # shown where mail apps can
        try:
            with smtplib.SMTP(self._host, self._port, timeout=10) as smtp:
                if self._starttls:
                    # Without a context, smtplib accepts any certificate (review S30).
                    smtp.starttls(context=tls_context())
                if self._username:
                    smtp.login(self._username, self._password)
                smtp.send_message(message)
        except (smtplib.SMTPException, OSError) as exc:
            # The kind of failure and the server's code go to the log, not its text: refusals
            # name the address, which is personal (review S39).
            reason = f"{type(exc).__name__} {getattr(exc, 'smtp_code', '')}".strip()
            logger.warning("Email %r not sent: %s", email.subject, reason)
            raise EmailNotSent(reason) from exc


def tls_context() -> ssl.SSLContext:
    """Checks the server's certificate and name against the system's trusted authorities."""
    return ssl.create_default_context()


class LoggedEmailSender:
    """No mail server configured: the message only goes to the log (subject and recipient,
    never the body, which holds a sign-in link)."""

    def send(self, to: str, email: Email) -> None:
        logger.warning("No SMTP_HOST set: not sending %r to %s", email.subject, to)


@dataclass
class RecordingEmailSender:
    """Tests: keeps what was sent."""

    sent: list[tuple[str, str, str]] = field(default_factory=list)  # to, subject, text
    html: list[str] = field(default_factory=list)

    def send(self, to: str, email: Email) -> None:
        self.sent.append((to, email.subject, email.text))
        self.html.append(email.html)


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
