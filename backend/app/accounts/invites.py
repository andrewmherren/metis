"""Invite-only mode: who may use the app (TECH_SPEC D38).

While `invite_only` is on, the app is for admins, members, and accounts whose *proven* email
has an open invite. Inviting an email also sends it a note with the app's address; the
person signs up with that email and confirms it. Everyone else sees "invite only right
now" and can still send feedback.

- An invite nobody takes up lapses after INVITE_DAYS (TECH_SPEC D50). Inviting the email
  again, or sending it again, renews it.
- An invite is used once (D51): the first time its person uses the app, their account
  is let in and the invite is deleted, so it can't outlive the account or be left behind
  under an old email.
- Invite-only decides who can create an account, not who keeps using one (D61): while the
  app is open, everyone who uses it is let in, so turning invite-only on later never shuts
  out an active account. An admin locks an account to stop it.
"""

import builtins
import uuid
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.accounts.email import EmailNotSent, EmailSender
from app.accounts.emails import Button, Email, compose
from app.accounts.groups import carry_over_invite
from app.accounts.learners import Principal
from app.accounts.security import SecurityKind, record_security
from app.domain import LearnerKind
from app.errors import AppError, ErrorCode
from app.models import InviteGroupRow, InviteRow, LearnerRow

INVITE_DAYS = 14
# Open invites one person (not an admin) may have at once: the app's email isn't theirs to
# spam with (D56).
MAX_OPEN_INVITES = 10


class NotInvited(AppError):
    pass


class AccountLocked(AppError):
    """Locked by an admin (D61)."""


def may_use(principal: Principal, invite_only: bool, invited: bool) -> bool:
    if principal.locked:
        return False
    if not invite_only or principal.is_admin or principal.admitted:
        return True
    return principal.kind is LearnerKind.ACCOUNT and principal.email_verified and invited


@dataclass(frozen=True, slots=True)
class Invite:
    email: str
    invited_at: datetime
    sent_at: datetime | None
    expires_at: datetime
    groups: tuple[uuid.UUID, ...] = ()  # joined when the invite is used (D55)
    invited_by: str | None = None  # the inviter's email, for admins (D56)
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
        """Refuse a learner who may not use the app now. An account is let in by its
        invite's first use (the invite goes), or by using the app while it's open."""
        if principal.locked:
            raise AccountLocked(ErrorCode.ACCOUNT_LOCKED)
        if principal.is_admin or principal.admitted:
            return
        account = principal.kind is LearnerKind.ACCOUNT and principal.learner_id is not None
        if not invite_only:
            if account:
                self._admit(principal)
            return
        invited = self.is_invited(principal.email)
        if not may_use(principal, invite_only, invited):
            raise NotInvited(ErrorCode.INVITE_ONLY)
        learner = self._admit(principal)
        invite = self._session.get(InviteRow, _key(principal.email or ""))
        assert invite is not None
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

    def _admit(self, principal: Principal) -> LearnerRow:
        learner = self._session.get(LearnerRow, principal.learner_id)
        assert learner is not None
        learner.admitted_at = self._clock()
        self._session.commit()
        return learner

    def may_sign_up(self, email: str) -> bool:
        """For the sign-up check: an open invite, or someone let in before signing up again
        (for example after the sign-in provider's accounts were rebuilt), unless locked."""
        if self.is_invited(email):
            return True
        members = select(func.count()).where(
            LearnerRow.admitted_at.is_not(None),
            LearnerRow.locked_at.is_(None),
            func.lower(LearnerRow.email) == _key(email),
        )
        return bool(self._session.scalar(members))

    def list(self) -> list[Invite]:
        rows = list(self._session.scalars(select(InviteRow).order_by(InviteRow.invited_at.desc())))
        groups: dict[str, list[uuid.UUID]] = {}
        for email, group_id in self._session.execute(
            select(InviteGroupRow.invite_email, InviteGroupRow.group_id)
        ):
            groups.setdefault(email, []).append(group_id)
        inviters = dict(
            self._session.execute(
                select(LearnerRow.id, LearnerRow.email).where(
                    LearnerRow.id.in_({r.invited_by for r in rows if r.invited_by})
                )
            ).all()
        )
        return [
            replace(
                self._view(r),
                groups=tuple(groups.get(r.email, ())),
                invited_by=inviters.get(r.invited_by) if r.invited_by else None,
            )
            for r in rows
        ]

    def sent_by(self, learner_id: uuid.UUID) -> builtins.list[Invite]:
        """The open invites someone sent, newest first (D56)."""
        rows = self._session.scalars(
            select(InviteRow)
            .where(InviteRow.invited_by == learner_id)
            .order_by(InviteRow.invited_at.desc())
        )
        return [self._view(r) for r in rows]

    def add_for(self, email: str, by: uuid.UUID, by_email: str | None, note: str = "") -> Invite:
        """An invite from someone with the invites feature, not an admin (D56): emailed, and
        capped. An address already invited is renewed and emailed again. The email names
        them by their address (D74); the privacy policy says so."""
        mine = {invite.email for invite in self.sent_by(by)}
        if _key(email) not in mine and len(mine) >= MAX_OPEN_INVITES:
            raise NotInvited(ErrorCode.TOO_MANY_INVITES, limit=MAX_OPEN_INVITES)
        return self.add(email, by, send=True, note=note, inviter=by_email)

    def notify(self, email: str, subject: str, body: str) -> bool:
        """A notice to someone with an account (a course shared with them, D60). Best effort:
        False if the mail server refused it."""
        message = compose(
            self._app_name,
            self._app_url,
            subject=subject,
            heading=subject,
            paragraphs=[body],
            button=Button("Open My courses", f"{self._app_url}/courses"),
        )
        try:
            self._mailer.send(_key(email), message)
        except EmailNotSent:
            return False
        return True

    def _invitation(self, to: str, inviter: str | None, note: str) -> Email:
        """From a person, it names them; from an admin, it comes from the app (D74), so an
        admin's own address isn't handed out with every invite."""
        app = self._app_name
        heading = f"{inviter} invited you to {app}" if inviter else f"You're invited to {app}"
        return compose(
            app,
            self._app_url,
            subject=heading,
            heading=heading,
            paragraphs=[
                *([note] if note else []),
                f"{app} is an AI tutor that teaches any topic one idea at a time. It maps the "
                "subject, finds where you are, and checks you've got each idea before building "
                "on it.",
                f"To join, create an account with this email address ({to}), then confirm it "
                "from the link we send you.",
            ],
            # Straight to sign-up. Not the address in the link: Cognito's sign-up form wouldn't
            # fill it in, and a link's address ends up in browser history and server logs.
            button=Button(f"Join {app}", f"{self._app_url.rstrip('/')}/join"),
            footnote=f"The invite lasts {INVITE_DAYS} days. "
            "If you weren't expecting it, you can ignore this email.",
        )

    def revoke_own(self, email: str, by: uuid.UUID) -> None:
        row = self._session.get(InviteRow, _key(email))
        if row is not None and row.invited_by == by:
            self.revoke(email, by)

    def add(
        self,
        email: str,
        by: uuid.UUID | None,
        send: bool = True,
        note: str = "",
        inviter: str | None = None,
    ) -> Invite:
        """Invite an email; `note` opens the email (e.g. who shared which course, D60), and
        `inviter` is who it says it's from (None: the app itself, as for admins)."""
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
                self._mailer.send(key, self._invitation(key, inviter, note))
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
