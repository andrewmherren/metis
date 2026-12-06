"""Who's learning: resolving each request to a learner, and signing in (TECH_SPEC D27).

- A signed-in learner sends the identity provider's access token; it's verified, and the
  first verified request creates their account row.
- An anonymous learner is a random token in an HttpOnly cookie, created when they first make
  something. Only its SHA-256 is stored, like a session id.
- Everyone else is a visitor who owns nothing yet.
Signing in moves the anonymous learner's maps into the account. Maps from before accounts
existed are claimed by an operator command, never on sign-in (review S9).
"""

import hashlib
import secrets
import threading
import uuid
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.accounts.dev_options import DEFAULTS, DevOptions
from app.accounts.groups import ADMIN_GROUP, groups_of, join
from app.accounts.identity import IdentityProvider, InvalidToken
from app.accounts.security import SecurityKind, record_security
from app.accounts.sessions import sign_in_expired
from app.analytics.activity import move_activity
from app.audit.retention import forget_activity
from app.domain import AuditLevel, LearnerKind, LearnerSettings, ThemeChoice
from app.errors import AppError, ErrorCode
from app.models import AgreementRow, CurriculumRow, LearnerRow, SecurityEventRow

# How much each activity-log level records, to tell turning it down from up.
_DETAIL = {AuditLevel.OFF: 0, AuditLevel.STANDARD: 1, AuditLevel.FULL: 2}

COOKIE = "learner"  # the anonymous learner's token
# Over HTTPS the cookie is __Host-: only this exact host, over HTTPS, may set it, so a
# subdomain can't plant one over it (review S28). Browsers refuse the prefix over HTTP.
SECURE_COOKIE = "__Host-learner"


def cookie_name(secure: bool) -> str:
    return SECURE_COOKIE if secure else COOKIE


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
    advisor_search: bool = False  # the course advisor may search the web (D59, D96)
    email_verified: bool = False
    is_admin: bool = False  # in the Admin group (D55)
    admitted: bool = False  # let in: may use the app while it's invite only (D61)
    locked: bool = False  # locked by an admin: may not use the app (D61)
    groups: frozenset[uuid.UUID] = frozenset()  # the user groups they're in (D55)
    dev_options: DevOptions = DEFAULTS  # saved Dev settings; apply only with the flag (D57)
    # Admin powers need a session that signed in after two-step was set up here (D48).
    signed_in_at: datetime | None = None  # this session's sign-in (the token's auth_time)
    two_step_since: datetime | None = None  # when two-step was last set up through the app


SEEN_EVERY = timedelta(days=1)  # how stale last_seen_at may get
REJECTION_WINDOW = timedelta(minutes=1)

VISITOR = Principal(None, LearnerKind.ANONYMOUS)


class RejectionLog:
    """Rejected tokens in the security log: one entry a minute at most, so a flood of bad
    tokens can't flood the log (review S8). Repeats are counted in memory and written to
    that entry when the minute is over, or every 25: no row is updated per request, so a
    flood doesn't queue on one row's lock (review S21)."""

    FLUSH_EVERY = 25

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.reset()

    def reset(self) -> None:
        self._row_id: int | None = None
        self._started: datetime | None = None
        self._repeats = 0

    def note(self, session: Session, error: str, now: datetime) -> None:
        with self._lock:
            current = self._started is not None and now - self._started < REJECTION_WINDOW
            if current:
                self._repeats += 1
                if self._repeats % self.FLUSH_EVERY == 0:
                    self._flush(session)
                return
            if self._row_id is not None and self._repeats:
                self._flush(session)
            row = record_security(session, SecurityKind.TOKEN_REJECTED, None, now, error=error)
            session.commit()
            self._row_id, self._started, self._repeats = row.id, now, 0

    def _flush(self, session: Session) -> None:
        session.execute(
            update(SecurityEventRow)
            .where(SecurityEventRow.id == self._row_id)
            .values(details=SecurityEventRow.details.op("||")({"repeats": self._repeats}))
        )
        session.commit()


REJECTIONS = RejectionLog()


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
                return _principal(row, self._session)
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
        return _principal(row, self._session), token

    def sign_in(
        self,
        principal: Principal,
        anonymous_cookie: str | None,
        address: str | None = None,
        device: str | None = None,
    ) -> Principal:
        """After signing in: bring over this browser's anonymous maps. (Maps from before
        accounts are claimed by an operator, never on sign-in: in production the first
        stranger to sign in would get them. Review S9; python -m app.accounts.admin.)"""
        if principal.kind is not LearnerKind.ACCOUNT or principal.learner_id is None:
            raise Unauthorized(ErrorCode.SIGN_IN_FIRST)
        account, now = principal.learner_id, self._clock()
        anonymous = self.resolve(None, anonymous_cookie) if anonymous_cookie else VISITOR
        if anonymous.learner_id is not None and anonymous.kind is LearnerKind.ANONYMOUS:
            moved = self._move_maps(anonymous.learner_id, account)
            # Their agreements go too: they cover the maps that moved (D67).
            self._session.execute(
                update(AgreementRow)
                .where(AgreementRow.learner_id == anonymous.learner_id)
                .values(learner_id=account)
            )
            # And their days of use, or the charts would count them as two learners (D70).
            move_activity(self._session, anonymous.learner_id, account)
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
        # Where from, so the learner can spot a sign-in that wasn't theirs (D52).
        record_security(
            self._session, SecurityKind.SIGNED_IN, account, now, address=address, device=device
        )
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
            if _DETAIL[audit_level] < _DETAIL[settings.audit_level]:
                # Consent withdrawn, or narrowed: what was recorded under it goes too (GDPR
                # gap assessment G6), not just what would have been recorded next.
                forget_activity(self._session, [row.id])
            settings = replace(settings, audit_level=audit_level)
        row.settings = settings.to_json()
        self._session.commit()
        return _principal(row, self._session)

    def principal_of(self, learner_id: uuid.UUID | None) -> Principal:
        """A learner as a Principal, for work done on their behalf outside a request."""
        row = self._session.get(LearnerRow, learner_id) if learner_id else None
        return _principal(row, self._session) if row is not None else VISITOR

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
        if sign_in_expired(identity.signed_in_at, self._clock()):
            raise Unauthorized(ErrorCode.SIGN_IN_EXPIRED)  # signed in too long ago (D75)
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
        return replace(_principal(row, self._session), signed_in_at=identity.signed_in_at)

    def _seen(self, row: LearnerRow) -> None:
        """Note the learner is active, at most once a day: it drives retention for anonymous
        learners (review B6), and needn't cost a write on every request."""
        now = self._clock()
        if row.last_seen_at < now - SEEN_EVERY:
            row.last_seen_at = now
            self._session.commit()

    def _record_rejection(self, error: str) -> None:
        REJECTIONS.note(self._session, error, self._clock())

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


def _principal(row: LearnerRow, session: Session) -> Principal:
    # Only accounts are in groups (D55); anonymous learners cost no query.
    groups = groups_of(session, row.id) if row.kind == LearnerKind.ACCOUNT.value else frozenset()
    return Principal(
        learner_id=row.id,
        kind=LearnerKind(row.kind),
        plan=row.plan,
        email=row.email,
        settings=LearnerSettings.from_json(row.settings),
        model_profile=row.model_profile,
        advisor_search=row.advisor_search,
        email_verified=row.email_verified,
        is_admin=ADMIN_GROUP in groups,
        admitted=row.admitted_at is not None,
        locked=row.locked_at is not None,
        groups=groups,
        dev_options=DevOptions.from_json(row.dev_options),
        two_step_since=row.two_step_enrolled_at,
    )


def promote_admin(session: Session, row: LearnerRow, admin_email: str, now: datetime) -> None:
    """The account with ADMIN_EMAIL becomes an admin once that email is verified (D38). A
    blank app gets its first admin this way; later admins are made from the dashboard."""
    if not admin_email or not row.email_verified or not row.email:
        return
    if row.email.strip().lower() != admin_email.strip().lower():
        return
    if not join(session, ADMIN_GROUP, row.id, now):
        return
    record_security(session, SecurityKind.ADMIN_GRANTED, row.id, now, by="ADMIN_EMAIL")
    session.commit()


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()
