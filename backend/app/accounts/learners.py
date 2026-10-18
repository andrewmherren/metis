"""Who's learning: resolving each request to a learner, and signing in (TECH_SPEC D27).

- A signed-in learner sends the identity provider's access token; it's verified, and the
  first verified request creates their account row.
- An anonymous learner is a random token in an HttpOnly cookie, created when they first make
  something. Only its SHA-256 is stored, like a session id.
- Everyone else is a visitor who owns nothing yet.
Signing in moves the anonymous learner's maps into the account, and the first account
claims any maps made before accounts existed.
"""

import hashlib
import secrets
import uuid
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.accounts.identity import IdentityProvider, InvalidToken
from app.accounts.security import SecurityKind, record_security
from app.domain import AuditLevel, LearnerKind, LearnerSettings, ThemeChoice
from app.errors import AppError, ErrorCode
from app.models import CurriculumRow, LearnerRow, SecurityEventRow

COOKIE = "learner"  # the anonymous learner's token
COOKIE_MAX_AGE = 60 * 60 * 24 * 365  # a year


class Unauthorized(AppError):
    """A token was sent but isn't valid (expired, forged, or for another app)."""


@dataclass(frozen=True, slots=True)
class Principal:
    learner_id: uuid.UUID | None  # None: a visitor who hasn't made anything yet
    kind: LearnerKind
    plan: str = "free"
    email: str | None = None
    settings: LearnerSettings = LearnerSettings()
    model_profile: str | None = None  # an operator's assignment (TECH_SPEC D32)
    email_verified: bool = False
    is_admin: bool = False


SEEN_EVERY = timedelta(days=1)  # how stale last_seen_at may get
REJECTION_WINDOW = timedelta(minutes=1)

VISITOR = Principal(None, LearnerKind.ANONYMOUS)


class Learners:
    def __init__(
        self,
        session: Session,
        clock: Callable[[], datetime],
        identity: IdentityProvider | None,
        admin_email: str = "",
    ) -> None:
        self._session, self._clock, self._identity = session, clock, identity
        self._admin_email = admin_email

    def resolve(self, bearer: str | None, cookie: str | None) -> Principal:
        if bearer and self._identity is not None:
            return self._account(bearer)
        if cookie:
            row = self._session.scalar(
                select(LearnerRow).where(
                    LearnerRow.anonymous_token_hash == _hash(cookie),
                    LearnerRow.merged_into.is_(None),
                )
            )
            if row is not None:
                self._seen(row)
                return _principal(row)
        return VISITOR

    def create_anonymous(self) -> tuple[Principal, str]:
        """A new anonymous learner; returns the token to set as their cookie."""
        token = secrets.token_urlsafe(32)
        now = self._clock()
        row = LearnerRow(
            kind=LearnerKind.ANONYMOUS.value,
            anonymous_token_hash=_hash(token),
            settings=LearnerSettings().to_json(),
            created_at=now,
            last_seen_at=now,
        )
        self._session.add(row)
        self._session.commit()
        return _principal(row), token

    def sign_in(self, principal: Principal, anonymous_cookie: str | None) -> Principal:
        """After signing in: bring over this browser's anonymous maps. (Maps from before
        accounts are claimed by an operator, never on sign-in: in production the first
        stranger to sign in would get them. Review S9; python -m app.accounts.admin.)"""
        if principal.kind is not LearnerKind.ACCOUNT or principal.learner_id is None:
            raise Unauthorized(ErrorCode.SIGN_IN_FIRST)
        account, now = principal.learner_id, self._clock()
        anonymous = self.resolve(None, anonymous_cookie) if anonymous_cookie else VISITOR
        if anonymous.learner_id is not None and anonymous.kind is LearnerKind.ANONYMOUS:
            moved = self._move_maps(anonymous.learner_id, account)
            self._session.execute(
                update(LearnerRow)
                .where(LearnerRow.id == anonymous.learner_id)
                .values(merged_into=account)
            )
            record_security(
                self._session,
                SecurityKind.ANONYMOUS_MERGED,
                account,
                now,
                anonymous_learner=str(anonymous.learner_id),
                maps=moved,
            )
        record_security(self._session, SecurityKind.SIGNED_IN, account, now)
        self._session.commit()
        return principal

    def update_settings(
        self,
        principal: Principal,
        theme: ThemeChoice | None = None,
        audit_level: AuditLevel | None = None,
    ) -> Principal:
        if principal.learner_id is None:
            raise Unauthorized(ErrorCode.NOTHING_TO_SAVE)
        row = self._session.get(LearnerRow, principal.learner_id)
        if row is None:
            raise Unauthorized(ErrorCode.NOTHING_TO_SAVE)
        settings = LearnerSettings.from_json(row.settings)
        if theme is not None:
            settings = replace(settings, theme=theme)
        if audit_level is not None and audit_level is not settings.audit_level:
            record_security(
                self._session,
                SecurityKind.SETTINGS_CHANGED,
                row.id,
                self._clock(),
                audit_level={"from": settings.audit_level.value, "to": audit_level.value},
            )
            settings = replace(settings, audit_level=audit_level)
        row.settings = settings.to_json()
        self._session.commit()
        return _principal(row)

    def principal_of(self, learner_id: uuid.UUID | None) -> Principal:
        """A learner as a Principal, for work done on their behalf outside a request."""
        row = self._session.get(LearnerRow, learner_id) if learner_id else None
        return _principal(row) if row is not None else VISITOR

    def claim_orphans(self, account: uuid.UUID) -> int:
        """Give maps that have no owner (made before accounts existed) to this account."""
        claimed = self._move_maps(None, account)
        if claimed:
            record_security(
                self._session, SecurityKind.MAPS_CLAIMED, account, self._clock(), maps=claimed
            )
        self._session.commit()
        return claimed

    # --- helpers ---

    def _account(self, bearer: str) -> Principal:
        assert self._identity is not None
        try:
            identity = self._identity.verify(bearer)
        except InvalidToken as exc:
            self._record_rejection(str(exc))
            raise Unauthorized(ErrorCode.SIGN_IN_EXPIRED) from exc
        query = select(LearnerRow).where(
            LearnerRow.oidc_issuer == identity.issuer, LearnerRow.oidc_subject == identity.subject
        )
        row = self._session.scalar(query)
        now = self._clock()
        if row is None:
            row = LearnerRow(
                kind=LearnerKind.ACCOUNT.value,
                oidc_issuer=identity.issuer,
                oidc_subject=identity.subject,
                email=identity.email,
                email_verified=identity.email_verified,
                settings=LearnerSettings().to_json(),
                created_at=now,
                last_seen_at=now,
            )
            self._session.add(row)
            try:
                self._session.flush()
                record_security(
                    self._session, SecurityKind.ACCOUNT_CREATED, row.id, now, email=identity.email
                )
                self._session.commit()
            except IntegrityError:  # a concurrent first request created it
                self._session.rollback()
                row = self._session.scalar(query)
                assert row is not None
        else:
            if identity.email and identity.email != row.email:
                row.email = identity.email  # a new email isn't proven yet
                row.email_verified = identity.email_verified
                self._session.commit()
            elif identity.email_verified and not row.email_verified:
                row.email_verified = True
                self._session.commit()
            self._seen(row)
        promote_admin(self._session, row, self._admin_email, now)
        return _principal(row)

    def _seen(self, row: LearnerRow) -> None:
        """Note the learner is active, at most once a day: it drives retention for anonymous
        learners (review B6), and needn't cost a write on every request."""
        now = self._clock()
        if row.last_seen_at < now - SEEN_EVERY:
            row.last_seen_at = now
            self._session.commit()

    def _record_rejection(self, error: str) -> None:
        """A rejected token, logged at most once a minute so a flood of bad tokens can't
        flood the security log (review S8); each repeat is counted in the next entry."""
        now = self._clock()
        recent = self._session.scalar(
            select(SecurityEventRow)
            .where(
                SecurityEventRow.kind == SecurityKind.TOKEN_REJECTED.value,
                SecurityEventRow.occurred_at > now - REJECTION_WINDOW,
            )
            .order_by(SecurityEventRow.occurred_at.desc())
            .limit(1)
        )
        if recent is not None:
            recent.details = {**recent.details, "repeats": recent.details.get("repeats", 0) + 1}
        else:
            record_security(self._session, SecurityKind.TOKEN_REJECTED, None, now, error=error)
        self._session.commit()

    def _move_maps(self, source: uuid.UUID | None, account: uuid.UUID) -> int:
        owner = CurriculumRow.owner_id
        condition = owner.is_(None) if source is None else owner == source
        moved = self._session.scalars(
            update(CurriculumRow)
            .where(condition)
            .values(owner_id=account)
            .returning(CurriculumRow.id)
        ).all()
        return len(moved)


def _principal(row: LearnerRow) -> Principal:
    return Principal(
        learner_id=row.id,
        kind=LearnerKind(row.kind),
        plan=row.plan,
        email=row.email,
        settings=LearnerSettings.from_json(row.settings),
        model_profile=row.model_profile,
        email_verified=row.email_verified,
        is_admin=row.is_admin,
    )


def promote_admin(session: Session, row: LearnerRow, admin_email: str, now: datetime) -> None:
    """The account with ADMIN_EMAIL becomes an admin once that email is verified (D38). A
    blank app gets its first admin this way; later admins are made from the dashboard."""
    if row.is_admin or not admin_email or not row.email_verified or not row.email:
        return
    if row.email.strip().lower() != admin_email.strip().lower():
        return
    row.is_admin = True
    record_security(session, SecurityKind.ADMIN_GRANTED, row.id, now, by="ADMIN_EMAIL")
    session.commit()


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()
