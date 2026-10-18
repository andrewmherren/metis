"""What an admin can see and do (TECH_SPEC D38). Every method checks the caller is an admin.

- Settings: the runtime knobs (app/runtime.py), with their .env defaults.
- Model keys: secrets stored encrypted (app/vault.py, D42); never shown again once saved.
- Usage: what the models cost, and how much the app is used.
- Invites: the list that lets people in while the app is invite only.
- Feedback: notes reviewed one after another, resolved as they're dealt with, filtered by
  who sent them (only notes sent with full context name their sender, by design: D29).
"""

import uuid
from collections import defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.accounts import Principal, SecurityKind, record_security
from app.accounts.invites import Invite, Invites
from app.accounts.usage import spent_since
from app.config import ConfigError
from app.errors import AppError, ErrorCode
from app.learning.errors import InvalidInput, NotFound
from app.models import (
    AuditEventRow,
    CurriculumRow,
    FeedbackRow,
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
    ) -> None:
        if not principal.is_admin:
            raise NotAdmin(ErrorCode.ADMINS_ONLY)
        self._session, self._clock, self._principal = session, clock, principal
        self._runtime, self._session_factory, self._invites = runtime, session_factory, invites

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
