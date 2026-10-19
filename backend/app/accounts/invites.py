"""Invite-only mode: who may use the app (TECH_SPEC D38).

While `invite_only` is on, the app is for admins, members, and accounts whose *proven* email
has an open invite. Inviting an email also sends it a note with the app's address; the
person signs up with that email and confirms it. Everyone else sees "invite only right
now" and can still send feedback.

- An invite nobody takes up lapses after INVITE_DAYS (TECH_SPEC D50). Inviting the email
  again, or sending it again, renews it.
- An invite is used once (D51): the first time its person uses the app, their account
  becomes a member and the invite is deleted. Access then belongs to the account, so it
  can't outlive it or be left behind under an old email. An admin can take it away.
"""

import uuid
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.accounts.email import EmailNotSent, EmailSender
from app.accounts.groups import carry_over_invite
from app.accounts.learners import Principal
from app.accounts.security import SecurityKind, record_security
from app.domain import LearnerKind
from app.errors import AppError, ErrorCode
from app.models import InviteGroupRow, InviteRow, LearnerRow

INVITE_DAYS = 14


class NotInvited(AppError):
    pass


def may_use(principal: Principal, invite_only: bool, invited: bool) -> bool:
    if not invite_only or principal.is_admin or principal.member:
        return True
    return principal.kind is LearnerKind.ACCOUNT and principal.email_verified and invited


@dataclass(frozen=True, slots=True)
class Invite:
    email: str
    invited_at: datetime
    sent_at: datetime | None
    expires_at: datetime
    groups: tuple[uuid.UUID, ...] = ()  # joined when the invite is used (D55)
    send_failed: bool = False  # saved, but the email was refused (just now)


class Invites:
    def __init__(
        self,
        session: Session,
        clock: Callable[[], datetime],
        mailer: EmailSender,
        app_url: str,
        app_name: str,
    ) -> None:
        self._session, self._clock, self._mailer = session, clock, mailer
        self._app_url, self._app_name = app_url, app_name

    def is_invited(self, email: str | None) -> bool:
        if not email:
            return False
        row = self._session.get(InviteRow, _key(email))
        return row is not None and not self._lapsed(row)

    def check(self, principal: Principal, invite_only: bool) -> None:
        """Refuse a learner who may not use the app now. An invite's first use makes the
        account a member, and the invite goes."""
        if not invite_only or principal.is_admin or principal.member:
            return
        invited = self.is_invited(principal.email)
        if not may_use(principal, invite_only, invited):
            raise NotInvited(ErrorCode.INVITE_ONLY)
        learner = self._session.get(LearnerRow, principal.learner_id)
        invite = self._session.get(InviteRow, _key(principal.email or ""))
        assert learner is not None and invite is not None
        learner.member = True
        carry_over_invite(self._session, invite.email, learner.id, self._clock())  # D55
        self._session.delete(invite)
        record_security(
            self._session,
            SecurityKind.INVITE_ACCEPTED,
            learner.id,
            self._clock(),
            email=invite.email,
        )
        self._session.commit()

    def may_sign_up(self, email: str) -> bool:
        """For the sign-up check: an open invite, or a member signing up again (for example
        after the sign-in provider's accounts were rebuilt)."""
        if self.is_invited(email):
            return True
        members = select(func.count()).where(
            LearnerRow.member.is_(True), func.lower(LearnerRow.email) == _key(email)
        )
        return bool(self._session.scalar(members))

    def list(self) -> list[Invite]:
        rows = self._session.scalars(select(InviteRow).order_by(InviteRow.invited_at.desc()))
        groups: dict[str, list[uuid.UUID]] = {}
        for email, group_id in self._session.execute(
            select(InviteGroupRow.invite_email, InviteGroupRow.group_id)
        ):
            groups.setdefault(email, []).append(group_id)
        return [replace(self._view(r), groups=tuple(groups.get(r.email, ()))) for r in rows]

    def add(self, email: str, by: uuid.UUID | None, send: bool = True) -> Invite:
        key = _key(email)
        if "@" not in key or len(key) > 320:
            raise NotInvited(ErrorCode.UNKNOWN_OPTION, field="email")
        now = self._clock()
        row = self._session.get(InviteRow, key)
        if row is None:
            row = InviteRow(email=key, invited_by=by, invited_at=now)
            self._session.add(row)
            record_security(self._session, SecurityKind.INVITED, by, now, email=key)
        else:
            row.invited_at = now  # inviting again renews it
        self._session.commit()
        failed = False
        if send:
            try:
                self._mailer.send(
                    key,
                    f"You're invited to {self._app_name}",
                    f"You're invited to try {self._app_name}, an AI tutor that teaches any topic "
                    "one idea at a time.\n\n"
                    f"Open {self._app_url}, create an account with this email address "
                    f"({key}), and confirm it from the link we send you.",
                )
            except EmailNotSent:
                failed = True  # the invite stands: they can still sign up with that email
            else:
                row.sent_at = self._clock()
                self._session.commit()
        return replace(self._view(row), send_failed=failed)

    def revoke(self, email: str, by: uuid.UUID | None) -> None:
        row = self._session.get(InviteRow, _key(email))
        if row is not None:
            self._session.delete(row)
            record_security(
                self._session, SecurityKind.INVITE_REVOKED, by, self._clock(), email=row.email
            )
            self._session.commit()

    def _lapsed(self, row: InviteRow) -> bool:
        return self._clock() >= _expiry(row)

    def _view(self, row: InviteRow) -> Invite:
        return Invite(row.email, row.invited_at, row.sent_at, _expiry(row))

    def accounts_with_email(self, email: str) -> int:
        query = select(func.count()).where(func.lower(LearnerRow.email) == _key(email))
        return self._session.scalar(query) or 0


def _expiry(row: InviteRow) -> datetime:
    return row.invited_at + timedelta(days=INVITE_DAYS)


def _key(email: str) -> str:
    return email.strip().lower()
