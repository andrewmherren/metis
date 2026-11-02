"""What an admin can see and do (TECH_SPEC D38). Every method checks the caller is an admin.

- Settings: the runtime knobs (app/runtime.py), with their .env defaults.
- Model keys: secrets stored encrypted (app/vault.py, D42); never shown again once saved.
- Usage: what the models cost, and how much the app is used.
- Invites: the list that lets people in while the app is invite only.
- Users: find accounts among many, make or unmake admins, delete accounts (D45).
- Feedback: notes reviewed one after another, resolved as they're dealt with, filtered by
  who sent them (only notes sent with full context name their sender, by design: D29).
"""

import uuid
from collections import defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import ColumnElement, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.accounts import Principal, SecurityKind, record_security
from app.accounts.directory import AccountDirectory, LocalDirectory
from app.accounts.features import FEATURES, MODES, Feature
from app.accounts.features import set_state as set_feature_state
from app.accounts.features import states as feature_states
from app.accounts.groups import ADMIN_GROUP, join, leave, members_of, set_invite_groups
from app.accounts.invites import Invite, Invites
from app.accounts.removal import delete_account
from app.accounts.usage import spent_since
from app.analytics.report import EngagementReport, engagement_report
from app.config import ConfigError
from app.errors import AppError, ErrorCode
from app.learning.errors import InvalidInput, NotFound
from app.legal.agreements import Agreements, Standing, needs_agreeing
from app.legal.documents import to_agree
from app.llm.profiles import PROFILES
from app.models import (
    AuditEventRow,
    CurriculumRow,
    FeedbackRow,
    GroupMemberRow,
    GroupRow,
    InviteRow,
    LearnerRow,
    LessonRow,
    ModelUsageRow,
)
from app.runtime import KNOBS, RuntimeSettings
from app.vault import SECRETS

TIMELINE = timedelta(minutes=15)  # how much of the audit trail a note shows before it


class NotAdmin(AppError):
    pass


@dataclass(frozen=True, slots=True)
class KnobView:
    name: str
    group: str
    label: str
    help: str
    kind: str
    choices: tuple[str, ...]
    value: Any
    default: Any  # the .env value
    overridden: bool


@dataclass(frozen=True, slots=True)
class SecretView:
    name: str
    label: str
    help: str
    source: str  # "dashboard", "env" (from .env), or "none"
    hint: str | None  # the last four characters, when stored here
    updated_at: datetime | None
    readable: bool  # False: stored under another SECRETS_KEY, so not in use


@dataclass(frozen=True, slots=True)
class UserView:
    id: uuid.UUID
    kind: str
    email: str | None
    email_verified: bool
    is_admin: bool  # in the Admin group (D55)
    locked_at: datetime | None  # locked by an admin (D61)
    groups: list[uuid.UUID]
    model_profile: str | None  # their own (D57); None: the default
    advisor_search: bool  # the course advisor may search the web for them (D59, D96)
    created_at: datetime
    last_seen_at: datetime
    maps: int
    agreed: dict[str, str]  # the newest version agreed to, by document (D67)
    agreed_current: bool  # every current document agreed to


@dataclass(frozen=True, slots=True)
class FeatureView:
    key: str
    label: str
    description: str
    mode: str  # off | everyone | groups
    groups: list[uuid.UUID]


@dataclass(frozen=True, slots=True)
class GroupView:
    id: uuid.UUID
    name: str
    builtin: bool  # the Admin group: can't be renamed or deleted
    members: int


@dataclass(frozen=True, slots=True)
class UserPage:
    users: list[UserView]
    total: int  # matching the filters, across every page
    page: int
    page_size: int
    agreements: list[Standing]  # how the users of this kind stand on each document (D67)


USERS_PER_PAGE = 50


@dataclass(frozen=True, slots=True)
class Tally:
    key: str
    cost_usd: float
    calls: int


@dataclass(frozen=True, slots=True)
class UsageSummary:
    days: int
    cost_usd: float
    calls: int
    web_searches: int
    by_day: list[Tally]
    by_task: list[Tally]
    by_model: list[Tally]
    by_profile: list[Tally]
    top_learners: list[Tally]
    accounts: int
    anonymous_learners: int
    new_learners: int
    maps_created: int
    lessons_finished: int


@dataclass(frozen=True, slots=True)
class FeedbackNote:
    id: int
    created_at: datetime
    text: str
    page: str
    context_level: str
    resolved: bool
    learner_id: uuid.UUID | None
    learner_email: str | None
    context: dict


@dataclass(frozen=True, slots=True)
class FeedbackSender:
    learner_id: uuid.UUID
    email: str | None
    notes: int


@dataclass(frozen=True, slots=True)
class TimelineEvent:
    occurred_at: datetime
    kind: str
    summary: str
    duration_ms: int | None
    data: dict


class Admin:
    def __init__(
        self,
        session: Session,
        clock: Callable[[], datetime],
        principal: Principal,
        runtime: RuntimeSettings,
        session_factory: Callable[[], Any],
        invites: Invites,
        directory: AccountDirectory | None = None,
        admin_email: str = "",
    ) -> None:
        if not principal.is_admin:
            raise NotAdmin(ErrorCode.ADMINS_ONLY)
        self._session, self._clock, self._principal = session, clock, principal
        self._runtime, self._session_factory, self._invites = runtime, session_factory, invites
        self._directory = directory or LocalDirectory()
        self._admin_email = admin_email.strip().lower()

    # --- settings ---

    def settings(self) -> list[KnobView]:
        current = self._runtime.current(self._session_factory)
        overrides = self._runtime.overrides()
        base = self._runtime.base
        return [
            KnobView(
                knob.name,
                knob.group,
                knob.label,
                knob.help,
                knob.kind,
                knob.choices,
                getattr(current, knob.name),
                getattr(base, knob.name),
                knob.name in overrides,
            )
            for knob in KNOBS
        ]

    def change_settings(self, changes: dict[str, Any]) -> list[KnobView]:
        now = self._clock()
        try:
            self._runtime.save(self._session_factory, changes, self._principal.learner_id, now)
        except ConfigError as exc:
            raise InvalidInput(ErrorCode.BAD_SETTING, reason=str(exc)) from exc
        record_security(
            self._session,
            SecurityKind.ADMIN_SETTINGS_CHANGED,
            self._principal.learner_id,
            now,
            changes={k: v for k, v in changes.items()},
        )
        self._session.commit()
        return self.settings()

    # --- model keys (D42) ---

    def secrets(self) -> list[SecretView]:
        self._runtime.current(self._session_factory)  # fresh from the database
        stored, base = self._runtime.stored_secrets(), self._runtime.base
        views = []
        for spec in SECRETS:
            held = stored.get(spec.name)
            from_env = getattr(base, spec.name)
            if held is not None and held.readable:
                source = "dashboard"
            elif from_env is not None and from_env.get_secret_value().strip():
                source = "env"
            else:
                source = "none"
            views.append(
                SecretView(
                    spec.name,
                    spec.label,
                    spec.help,
                    source,
                    held.hint if held else None,
                    held.updated_at if held else None,
                    held.readable if held else True,
                )
            )
        return views

    def set_secret(self, name: str, value: str | None) -> list[SecretView]:
        """Store a key (None removes it, falling back to .env). Logged, never its value."""
        now = self._clock()
        try:
            self._runtime.save_secret(
                self._session_factory, name, value, self._principal.learner_id, now
            )
        except ConfigError as exc:
            raise InvalidInput(ErrorCode.BAD_SETTING, reason=str(exc)) from exc
        record_security(
            self._session,
            SecurityKind.ADMIN_SECRET_CHANGED,
            self._principal.learner_id,
            now,
            name=name,
            removed=value is None,
        )
        self._session.commit()
        return self.secrets()

    # --- usage ---

    def engagement(self, days: int, zone: ZoneInfo) -> EngagementReport:
        """How the app is used, in aggregate, without the admins' own use (D70)."""
        return engagement_report(self._session, self._clock(), zone, days, members_of(ADMIN_GROUP))

    def usage(self, days: int) -> UsageSummary:
        since = self._clock() - timedelta(days=days)
        rows = spent_since(self._session, since)
        emails = self._emails({r.learner_id for r in rows if r.learner_id})

        def learner(row: ModelUsageRow) -> str:
            if row.learner_id is None:
                return "(no learner)"
            return emails.get(row.learner_id) or f"anonymous {str(row.learner_id)[:8]}"

        count = self._count
        return UsageSummary(
            days=days,
            cost_usd=round(sum(r.cost_usd for r in rows), 4),
            calls=len(rows),
            web_searches=sum(r.web_searches for r in rows),
            by_day=_tally(rows, lambda r: r.occurred_at.date().isoformat(), sort_by_key=True),
            by_task=_tally(rows, lambda r: r.task),
            by_model=_tally(rows, lambda r: r.model),
            by_profile=_tally(rows, lambda r: r.profile),
            top_learners=_tally(rows, learner)[:10],
            accounts=count(LearnerRow, LearnerRow.kind == "account"),
            anonymous_learners=count(
                LearnerRow, (LearnerRow.kind == "anonymous") & LearnerRow.merged_into.is_(None)
            ),
            new_learners=count(LearnerRow, LearnerRow.created_at >= since),
            maps_created=count(CurriculumRow, CurriculumRow.created_at >= since),
            lessons_finished=count(LessonRow, LessonRow.finished_at >= since),
        )

    # --- invites ---

    def invites(self) -> list[Invite]:
        return self._invites.list()

    def invite(self, email: str, send: bool = True) -> Invite:
        return self._invites.add(email, self._principal.learner_id, send)

    def revoke_invite(self, email: str) -> None:
        self._invites.revoke(email, self._principal.learner_id)

    # --- feature flags (D56) ---

    def features(self) -> list[FeatureView]:
        return [
            FeatureView(
                feature.value,
                FEATURES[feature].label,
                FEATURES[feature].description,
                state.mode,
                sorted(state.groups),
            )
            for feature, state in feature_states(self._session).items()
        ]

    def set_feature(self, key: str, mode: str, group_ids: list[uuid.UUID]) -> list[FeatureView]:
        if key not in set(Feature):
            raise NotFound(ErrorCode.FEATURE_NOT_FOUND)
        if mode not in MODES:
            raise InvalidInput(ErrorCode.BAD_SETTING, reason="off, everyone or groups")
        groups = [self._group(g).id for g in group_ids]
        now = self._clock()
        set_feature_state(
            self._session,
            Feature(key),
            mode,
            groups,
            self._principal.learner_id,
            now,  # type: ignore[arg-type]
        )
        record_security(
            self._session,
            SecurityKind.ADMIN_FEATURE_CHANGED,
            self._principal.learner_id,
            now,
            feature=key,
            mode=mode,
            groups=[str(g) for g in groups],
        )
        self._session.commit()
        return self.features()

    # --- groups (D55) ---

    def groups(self) -> list[GroupView]:
        counts = dict(
            self._session.execute(
                select(GroupMemberRow.group_id, func.count()).group_by(GroupMemberRow.group_id)
            ).all()
        )
        rows = self._session.scalars(
            select(GroupRow).order_by(GroupRow.builtin.desc(), GroupRow.name)
        )
        return [GroupView(g.id, g.name, g.builtin, counts.get(g.id, 0)) for g in rows]

    def create_group(self, name: str) -> list[GroupView]:
        self._session.add(
            GroupRow(name=self._group_name(name), builtin=False, created_at=self._clock())
        )
        self._commit_group_change()
        return self.groups()

    def rename_group(self, group_id: uuid.UUID, name: str) -> list[GroupView]:
        group = self._group(group_id)
        if group.builtin:
            raise InvalidInput(ErrorCode.BAD_SETTING, reason="the Admin group keeps its name")
        group.name = self._group_name(name)
        self._commit_group_change()
        return self.groups()

    def delete_group(self, group_id: uuid.UUID) -> list[GroupView]:
        group = self._group(group_id)
        if group.builtin:
            raise InvalidInput(ErrorCode.BAD_SETTING, reason="the Admin group can't be deleted")
        self._session.delete(group)  # its memberships and invite groups go with it
        self._session.commit()
        return self.groups()

    def set_user_groups(self, learner_id: uuid.UUID, group_ids: list[uuid.UUID]) -> UserView:
        """Put an account in exactly these groups. The Admin group goes through the admin
        rules (set_admin)."""
        row = self._account(learner_id)
        wanted = {self._group(g).id for g in group_ids}
        current = set(self._groups_by_learner([row.id]).get(row.id, []))
        if (ADMIN_GROUP in wanted) != (ADMIN_GROUP in current):
            self.set_admin(row.id, ADMIN_GROUP in wanted)
        now = self._clock()
        for group_id in (wanted - current) - {ADMIN_GROUP}:
            join(self._session, group_id, row.id, now)
        for group_id in (current - wanted) - {ADMIN_GROUP}:
            leave(self._session, group_id, row.id)
        self._session.commit()
        return self._user(row.id)

    def set_invite_groups(self, email: str, group_ids: list[uuid.UUID]) -> list[Invite]:
        """Groups an invited person joins when they first use the app. Not the Admin group:
        admins are made once someone has joined and proven their email."""
        wanted = [self._group(g).id for g in group_ids]
        if ADMIN_GROUP in wanted:
            raise InvalidInput(
                ErrorCode.BAD_SETTING, reason="make someone an admin once they've joined"
            )
        if self._session.get(InviteRow, email.strip().lower()) is None:
            raise NotFound(ErrorCode.INVITE_NOT_FOUND)
        set_invite_groups(self._session, email.strip().lower(), wanted)
        self._session.commit()
        return self.invites()

    def _group(self, group_id: uuid.UUID) -> GroupRow:
        group = self._session.get(GroupRow, group_id)
        if group is None:
            raise NotFound(ErrorCode.GROUP_NOT_FOUND)
        return group

    def _group_name(self, name: str) -> str:
        name = " ".join(name.split())
        if not name or len(name) > 60:
            raise InvalidInput(
                ErrorCode.BAD_SETTING, reason="a group needs a name of 1 to 60 characters"
            )
        return name

    def _commit_group_change(self) -> None:
        try:
            self._session.commit()
        except IntegrityError:
            self._session.rollback()
            raise InvalidInput(
                ErrorCode.BAD_SETTING, reason="there's already a group with that name"
            ) from None

    # --- users (D45) ---

    def users(
        self,
        query: str = "",
        admins_only: bool = False,
        kind: str = "account",
        page: int = 1,
        not_agreed: bool = False,
    ) -> UserPage:
        """A page of learners, most recently seen first: search by email, or by id."""
        maps = (
            select(func.count(CurriculumRow.id))
            .where(CurriculumRow.owner_id == LearnerRow.id)
            .scalar_subquery()
        )
        conditions: list[ColumnElement[bool]] = [LearnerRow.merged_into.is_(None)]
        if kind in ("account", "anonymous"):
            conditions.append(LearnerRow.kind == kind)
        if admins_only:
            conditions.append(LearnerRow.id.in_(members_of(ADMIN_GROUP)))
        if not_agreed:
            conditions.append(needs_agreeing())
        if query.strip():
            text = query.strip()
            try:
                conditions.append(LearnerRow.id == uuid.UUID(text))
            except ValueError:
                conditions.append(LearnerRow.email.ilike(f"%{_like(text)}%", escape="\\"))
        total = self._session.scalar(select(func.count(LearnerRow.id)).where(*conditions)) or 0
        page = max(page, 1)
        rows = self._session.execute(
            select(LearnerRow, maps)
            .where(*conditions)
            .order_by(LearnerRow.last_seen_at.desc(), LearnerRow.id)
            .offset((page - 1) * USERS_PER_PAGE)
            .limit(USERS_PER_PAGE)
        ).all()
        ids = [row.id for row, _ in rows]
        groups = self._groups_by_learner(ids)
        agreed = Agreements(self._session, self._clock).latest_of(ids)
        return UserPage(
            [
                _user(row, count, groups.get(row.id, []), agreed.get(row.id, {}))
                for row, count in rows
            ],
            total,
            page,
            USERS_PER_PAGE,
            Agreements(self._session, self._clock).standing(self._population(kind)),
        )

    @staticmethod
    def _population(kind: str) -> list[ColumnElement[bool]]:
        """The learners a Users page counts in its summary: all of that kind."""
        conditions: list[ColumnElement[bool]] = [LearnerRow.merged_into.is_(None)]
        if kind in ("account", "anonymous"):
            conditions.append(LearnerRow.kind == kind)
        return conditions

    def set_admin(self, learner_id: uuid.UUID, admin: bool) -> UserView:
        """Make an account an admin, or not. An admin still needs two-step sign-in before
        the admin tools open for them (review S18). An admin may step down (the dashboard asks
        first), but the ADMIN_EMAIL account always stays one, so someone can undo it."""
        row = self._account(learner_id)
        if admin and not row.email_verified:
            raise InvalidInput(ErrorCode.BAD_SETTING, reason="their email isn't proven yet")
        if not admin and self._is_first_admin(row):
            raise InvalidInput(
                ErrorCode.BAD_SETTING, reason="that's the ADMIN_EMAIL account; change it there"
            )
        changed = (
            join(self._session, ADMIN_GROUP, row.id, self._clock())
            if admin
            else leave(self._session, ADMIN_GROUP, row.id)
        )
        if changed:
            kind = SecurityKind.ADMIN_GRANTED if admin else SecurityKind.ADMIN_REVOKED
            record_security(
                self._session, kind, row.id, self._clock(), by=str(self._principal.learner_id)
            )
            self._session.commit()
        return self._user(row.id)

    def set_locked(self, learner_id: uuid.UUID, locked: bool) -> UserView:
        """Lock an account (abuse, leaked credentials) or unlock it (D61). Locking also signs
        it out everywhere at the sign-in provider. Never yourself or the ADMIN_EMAIL account,
        so there's always an admin who can unlock."""
        row = self._account(learner_id)
        if row.id == self._principal.learner_id:
            raise InvalidInput(ErrorCode.BAD_SETTING, reason="you can't lock your own account")
        if locked and self._is_first_admin(row):
            raise InvalidInput(
                ErrorCode.BAD_SETTING, reason="that's the ADMIN_EMAIL account; change it there"
            )
        if (row.locked_at is not None) == locked:
            return self._user(row.id)
        now = self._clock()
        row.locked_at, row.locked_by = (now, self._principal.learner_id) if locked else (None, None)
        record_security(
            self._session,
            SecurityKind.ACCOUNT_LOCKED if locked else SecurityKind.ACCOUNT_UNLOCKED,
            row.id,
            now,
            by=str(self._principal.learner_id),
        )
        self._session.commit()
        if locked and row.oidc_subject:
            self._directory.sign_out(row.oidc_subject)
        return self._user(row.id)

    def set_profile(self, learner_id: uuid.UUID, profile: str | None) -> UserView:
        """Which AI models teach someone (D57): a profile of their own, or the default."""
        if profile is not None and profile not in PROFILES:
            raise InvalidInput(ErrorCode.UNKNOWN_OPTION, field="profile")
        row = self._account(learner_id)
        row.model_profile = profile
        self._session.commit()
        return self._user(row.id)

    def set_advisor_search(self, learner_id: uuid.UUID, allowed: bool) -> UserView:
        """Whether the course advisor may search the web for someone (D59, D96)."""
        row = self._account(learner_id)
        row.advisor_search = allowed
        self._session.commit()
        return self._user(row.id)

    def delete_user(self, learner_id: uuid.UUID) -> None:
        """Delete a learner and everything that's theirs; for an account, also its sign-in
        account and its invite, so it can't simply sign back in."""
        row = self._session.get(LearnerRow, learner_id)
        if row is None or row.merged_into is not None:
            raise NotFound(ErrorCode.USER_NOT_FOUND)
        if row.id == self._principal.learner_id:
            raise InvalidInput(ErrorCode.BAD_SETTING, reason="you can't delete your own account")
        if self._is_first_admin(row):
            raise InvalidInput(
                ErrorCode.BAD_SETTING, reason="that's the ADMIN_EMAIL account; change it there"
            )
        delete_account(
            self._session,
            self._directory,
            self._invites,
            row,
            self._principal.learner_id,
            self._clock(),
        )

    def _account(self, learner_id: uuid.UUID) -> LearnerRow:
        row = self._session.get(LearnerRow, learner_id)
        if row is None or row.kind != "account":
            raise NotFound(ErrorCode.USER_NOT_FOUND)
        return row

    def _is_first_admin(self, row: LearnerRow) -> bool:
        return bool(self._admin_email) and (row.email or "").lower() == self._admin_email

    def _user(self, learner_id: uuid.UUID) -> UserView:
        maps = self._count(CurriculumRow, CurriculumRow.owner_id == learner_id)
        row = self._session.get(LearnerRow, learner_id)
        assert row is not None
        agreed = Agreements(self._session, self._clock).latest_of([learner_id])
        return _user(
            row,
            maps,
            self._groups_by_learner([learner_id]).get(learner_id, []),
            agreed.get(learner_id, {}),
        )

    def _groups_by_learner(self, ids: list[uuid.UUID]) -> dict[uuid.UUID, list[uuid.UUID]]:
        groups: dict[uuid.UUID, list[uuid.UUID]] = {}
        if ids:
            rows = self._session.execute(
                select(GroupMemberRow.learner_id, GroupMemberRow.group_id).where(
                    GroupMemberRow.learner_id.in_(ids)
                )
            )
            for learner, group in rows:
                groups.setdefault(learner, []).append(group)
        return groups

    # --- feedback ---

    def feedback(
        self,
        include_resolved: bool = False,
        learner_id: uuid.UUID | None = None,
        anonymous_only: bool = False,
    ) -> list[FeedbackNote]:
        """Notes oldest first, so they can be worked through in order."""
        query = select(FeedbackRow)
        if not include_resolved:
            query = query.where(FeedbackRow.resolved_at.is_(None))
        if learner_id is not None:
            query = query.where(FeedbackRow.learner_id == learner_id)
        elif anonymous_only:
            query = query.where(FeedbackRow.learner_id.is_(None))
        rows = list(self._session.scalars(query.order_by(FeedbackRow.created_at)))
        emails = self._emails({r.learner_id for r in rows if r.learner_id})
        return [_note(r, emails.get(r.learner_id) if r.learner_id else None) for r in rows]

    def export_feedback(
        self,
        include_resolved: bool = False,
        learner_id: uuid.UUID | None = None,
        anonymous_only: bool = False,
    ) -> list[tuple[FeedbackNote, list[TimelineEvent]]]:
        """The notes the dashboard would list, each with its timeline (D47)."""
        notes = self.feedback(include_resolved, learner_id, anonymous_only)
        return [(note, self.timeline(note.id)) for note in notes]

    def export_notes(self, ids: Iterable[int]) -> list[tuple[FeedbackNote, list[TimelineEvent]]]:
        """These notes, each with its timeline, oldest first; ids that aren't notes are
        skipped (D49)."""
        rows = self._session.scalars(
            select(FeedbackRow).where(FeedbackRow.id.in_(set(ids))).order_by(FeedbackRow.created_at)
        )
        notes = [_note(row, None) for row in rows]
        return [(note, self.timeline(note.id)) for note in notes]

    def feedback_senders(self) -> list[FeedbackSender]:
        rows = self._session.execute(
            select(FeedbackRow.learner_id, func.count())
            .where(FeedbackRow.learner_id.is_not(None))
            .group_by(FeedbackRow.learner_id)
        ).all()
        emails = self._emails({learner for learner, _ in rows})
        return sorted(
            (
                FeedbackSender(learner, emails.get(learner), count)
                for learner, count in rows
                if learner is not None
            ),
            key=lambda s: (s.email or "", str(s.learner_id)),
        )

    def timeline(self, note_id: int) -> list[TimelineEvent]:
        """What the app did for the sender in the minutes before a full-context note: their
        requests, and background work on their maps; on the note's map if it names one.
        Never another learner's: they chose to share nothing (review S26)."""
        row = self._note_row(note_id)
        if row.context_level != "full" or row.learner_id is None:
            return []
        theirs = select(CurriculumRow.id).where(CurriculumRow.owner_id == row.learner_id)
        query = select(AuditEventRow).where(
            AuditEventRow.occurred_at >= row.created_at - TIMELINE,
            AuditEventRow.occurred_at <= row.created_at,
            or_(
                AuditEventRow.learner_id == row.learner_id,
                AuditEventRow.curriculum_id.in_(theirs),
            ),
        )
        if row.curriculum_id is not None:
            query = query.where(AuditEventRow.curriculum_id == row.curriculum_id)
        events = self._session.scalars(query.order_by(AuditEventRow.id))
        return [
            TimelineEvent(e.occurred_at, e.kind, e.summary, e.duration_ms, e.data or {})
            for e in events
        ]

    def resolve_many(self, ids: Iterable[int], resolved: bool = True) -> list[int]:
        """Mark these notes resolved (or open again), e.g. the ids Claude listed after working
        through an export (D49). Returns the ids that were notes."""
        rows = list(self._session.scalars(select(FeedbackRow).where(FeedbackRow.id.in_(set(ids)))))
        now = self._clock()
        for row in rows:
            if resolved and row.resolved_at is None:
                row.resolved_at = now
            elif not resolved:
                row.resolved_at = None
        self._session.commit()
        return sorted(row.id for row in rows)

    def resolve(self, note_id: int, resolved: bool = True) -> FeedbackNote:
        row = self._note_row(note_id)
        row.resolved_at = self._clock() if resolved else None
        self._session.commit()
        email = self._emails({row.learner_id}).get(row.learner_id) if row.learner_id else None
        return _note(row, email)

    # --- helpers ---

    def _note_row(self, note_id: int) -> FeedbackRow:
        row = self._session.get(FeedbackRow, note_id)
        if row is None:
            raise NotFound(ErrorCode.NOTE_NOT_FOUND)
        return row

    def _emails(self, ids: Iterable[uuid.UUID | None]) -> dict[uuid.UUID, str | None]:
        wanted = [i for i in ids if i is not None]
        if not wanted:
            return {}
        rows = self._session.execute(
            select(LearnerRow.id, LearnerRow.email).where(LearnerRow.id.in_(wanted))
        )
        return {learner: email for learner, email in rows}

    def _count(self, model: type, condition) -> int:
        return self._session.scalar(select(func.count()).select_from(model).where(condition)) or 0


def _user(row: LearnerRow, maps: int, groups: list[uuid.UUID], agreed: dict[str, str]) -> UserView:
    return UserView(
        row.id,
        row.kind,
        row.email,
        row.email_verified,
        ADMIN_GROUP in groups,
        row.locked_at,
        sorted(groups),
        row.model_profile,
        row.advisor_search,
        row.created_at,
        row.last_seen_at,
        maps,
        agreed,
        all(doc.kind in agreed and doc.accepts(agreed[doc.kind]) for doc in to_agree()),
    )


def _like(text: str) -> str:
    """Search text with LIKE's own characters taken literally."""
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _note(row: FeedbackRow, email: str | None) -> FeedbackNote:
    return FeedbackNote(
        row.id,
        row.created_at,
        row.text,
        row.page,
        row.context_level,
        row.resolved_at is not None,
        row.learner_id,
        email,
        row.context or {},
    )


def _tally(
    rows: Iterable[ModelUsageRow], key: Callable[[ModelUsageRow], str], sort_by_key: bool = False
) -> list[Tally]:
    cost: dict[str, float] = defaultdict(float)
    calls: dict[str, int] = defaultdict(int)
    for row in rows:
        cost[key(row)] += row.cost_usd
        calls[key(row)] += 1
    keys = sorted(cost) if sort_by_key else sorted(cost, key=lambda k: -cost[k])
    return [Tally(k, round(cost[k], 4), calls[k]) for k in keys]
