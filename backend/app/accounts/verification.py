"""Proving an email with a link the app sends (TECH_SPEC D38).

Invites and the first admin are keyed on email, and an email typed at sign-up proves
nothing (review S12). When the sign-in provider vouches for it (`email_verified` in the
token; Cognito once verification is on) that's enough. Otherwise the app sends its own
link: Keycloak's verification would need its realm rebuilt, losing local accounts.
"""

import hashlib
import secrets
import uuid
from collections.abc import Callable
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.accounts.email import EmailNotSent, EmailSender
from app.accounts.emails import Button, compose
from app.accounts.learners import promote_admin
from app.accounts.security import SecurityKind, record_security
from app.errors import AppError, ErrorCode
from app.models import EmailVerificationRow, LearnerRow

LINK_LIFETIME = timedelta(hours=24)
RESEND_AFTER = timedelta(minutes=2)  # one link at a time per learner


class VerificationFailed(AppError):
    pass


class EmailVerifications:
    def __init__(
        self,
        session: Session,
        clock: Callable[[], datetime],
        mailer: EmailSender,
        app_url: str,
        app_name: str,
        admin_email: str = "",
    ) -> None:
        self._session, self._clock, self._mailer = session, clock, mailer
        self._app_url, self._app_name, self._admin_email = app_url, app_name, admin_email

    def send(self, learner_id: uuid.UUID) -> None:
        """Email a link that proves the account's email. Quietly does nothing if it's
        already proven or a link went out moments ago."""
        row = self._session.get(LearnerRow, learner_id)
        if row is None or not row.email or row.email_verified:
            return
        now = self._clock()
        recent = self._session.scalar(
            select(EmailVerificationRow).where(
                EmailVerificationRow.learner_id == learner_id,
                EmailVerificationRow.created_at > now - RESEND_AFTER,
            )
        )
        if recent is not None:
            return
        token = secrets.token_urlsafe(32)
        self._session.add(
            EmailVerificationRow(
                token_hash=_hash(token),
                learner_id=learner_id,
                email=row.email,
                created_at=now,
                expires_at=now + LINK_LIFETIME,
            )
        )
        self._session.commit()
        try:
            self._mailer.send(
                row.email,
                compose(
                    self._app_name,
                    self._app_url,
                    subject=f"Confirm your email for {self._app_name}",
                    heading="Confirm your email",
                    paragraphs=[f"Confirm this is your email address for {self._app_name}."],
                    button=Button(
                        "Confirm my email", f"{self._app_url}/verify-email?token={token}"
                    ),
                    footnote="The link works once and expires in 24 hours. "
                    "If you didn't ask for it, you can ignore this email.",
                ),
            )
        except EmailNotSent as exc:
            raise VerificationFailed(ErrorCode.EMAIL_NOT_SENT) from exc

    def confirm(self, token: str) -> uuid.UUID:
        """Mark the email proven; returns the learner. The link must be unused, unexpired,
        and for the email the account has now."""
        now = self._clock()
        link = self._session.get(EmailVerificationRow, _hash(token))
        if link is None or link.used_at is not None or link.expires_at < now:
            raise VerificationFailed(ErrorCode.VERIFICATION_FAILED)
        row = self._session.get(LearnerRow, link.learner_id)
        if row is None or (row.email or "").lower() != link.email.lower():
            raise VerificationFailed(ErrorCode.VERIFICATION_FAILED)
        link.used_at = now
        if not row.email_verified:
            row.email_verified = True
            record_security(self._session, SecurityKind.EMAIL_VERIFIED, row.id, now)
        self._session.commit()
        promote_admin(self._session, row, self._admin_email, now)
        return row.id


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()
