"""Database tables. Rows are mapped to engine domain objects in app/learning/mapping.py.

Each curriculum belongs to one learner (anonymous or signed in, TECH_SPEC D27); learner
state hangs off the curriculum.
Concepts are keyed by a stable `key` within a curriculum so learner state can survive
curriculum versions (TECH_SPEC D15).
"""

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    Date,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

from app.domain import CurriculumStatus


class Base(DeclarativeBase):
    pass


def _concept_fk() -> ForeignKeyConstraint:
    return ForeignKeyConstraint(
        ["curriculum_id", "concept_key"],
        ["concepts.curriculum_id", "concepts.key"],
        ondelete="CASCADE",
    )


class LearnerRow(Base):
    """Whoever is learning: an anonymous browser (a cookie) or an account (OIDC subject).

    Passwords and sign-in live in the identity provider, never here (TECH_SPEC D27).
    """

    __tablename__ = "learners"
    __table_args__ = (UniqueConstraint("oidc_issuer", "oidc_subject"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    kind: Mapped[str] = mapped_column(String(16))  # domain.LearnerKind
    oidc_issuer: Mapped[str | None] = mapped_column(String(300))
    oidc_subject: Mapped[str | None] = mapped_column(String(300))
    email: Mapped[str | None] = mapped_column(String(320))
    # Anonymous learners: SHA-256 of the random cookie token (the token itself isn't stored).
    anonymous_token_hash: Mapped[str | None] = mapped_column(String(64), unique=True)
    plan: Mapped[str] = mapped_column(String(32), default="free")  # accounts.Plan
    settings: Mapped[dict] = mapped_column(JSONB, default=dict)  # domain.LearnerSettings
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # Accounts only: the email is proven, by the sign-in provider or by our own link (D38).
    email_verified: Mapped[bool] = mapped_column(default=False, server_default=text("false"))
    # When the account was let in (D61): by its invite's first use, or by using the app while
    # it was open. Never shown: it keeps an account whose email isn't proven yet out until it
    # is, and keeps accounts from an open period in when invite-only is turned on.
    admitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Locked by an admin (abuse, leaked credentials): it can't use the app until unlocked.
    locked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    locked_by: Mapped[uuid.UUID | None]
    # When two-step sign-in was last set up through the app; admin sessions must sign in
    # after it (D48).
    two_step_enrolled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Their own model profile (app/llm/profiles.py, D32), set by an admin (D57, D96). None: the
    # default.
    model_profile: Mapped[str | None] = mapped_column(String(32))
    # The course advisor may search the web for them (D59), set by an admin (D96).
    advisor_search: Mapped[bool] = mapped_column(default=False, server_default=text("false"))
    # Their Dev settings (app/accounts/dev_options.py, D57).
    dev_options: Mapped[dict] = mapped_column(JSONB, default=dict, server_default="{}")
    # An anonymous learner who later signed in: their maps moved to this account.
    merged_into: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("learners.id"))


# The built-in Admin group: its members are the admins (TECH_SPEC D55). A fixed id, so code
# and migrations can name it.
ADMIN_GROUP = uuid.UUID("00000000-0000-0000-0000-00000000ad01")


class GroupRow(Base):
    """A named set of accounts, which features can be turned on for (D55, D56)."""

    __tablename__ = "groups"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(60), unique=True)
    builtin: Mapped[bool] = mapped_column(default=False, server_default=text("false"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class GroupMemberRow(Base):
    __tablename__ = "group_members"

    group_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("groups.id", ondelete="CASCADE"), primary_key=True
    )
    learner_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("learners.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    added_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class InviteGroupRow(Base):
    """Groups an invited person joins when their invite is used (D55)."""

    __tablename__ = "invite_groups"

    invite_email: Mapped[str] = mapped_column(
        ForeignKey("invites.email", ondelete="CASCADE"), primary_key=True
    )
    group_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("groups.id", ondelete="CASCADE"), primary_key=True
    )


class FeatureFlagRow(Base):
    """A feature turned on for everyone, some groups or nobody (D56). A flag without a row
    is on for the Admin group (app/accounts/features.py)."""

    __tablename__ = "feature_flags"

    key: Mapped[str] = mapped_column(String(40), primary_key=True)  # features.Feature
    mode: Mapped[str] = mapped_column(String(10))  # off | everyone | groups
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_by: Mapped[uuid.UUID | None]


class FeatureFlagGroupRow(Base):
    __tablename__ = "feature_flag_groups"

    flag_key: Mapped[str] = mapped_column(
        ForeignKey("feature_flags.key", ondelete="CASCADE"), primary_key=True
    )
    group_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("groups.id", ondelete="CASCADE"), primary_key=True
    )


class EmailVerificationRow(Base):
    """A link sent to prove an email (D38). Only the token's hash is stored."""

    __tablename__ = "email_verifications"

    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    learner_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("learners.id", ondelete="CASCADE"), index=True
    )
    email: Mapped[str] = mapped_column(String(320))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class InviteRow(Base):
    """An open invite: an email that may sign up while the app is invite only (D38, D51).
    Stored lower-case. Once used, it's replaced by the account's membership."""

    __tablename__ = "invites"

    email: Mapped[str] = mapped_column(String(320), primary_key=True)
    invited_by: Mapped[uuid.UUID | None]  # the admin; no foreign key: the list outlives them
    invited_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AppSettingRow(Base):
    """A setting the admin changed from its .env value (app/runtime.py, TECH_SPEC D38)."""

    __tablename__ = "app_settings"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[Any] = mapped_column(JSONB)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_by: Mapped[uuid.UUID | None]  # the admin; no foreign key: the log outlives them


class AppSecretRow(Base):
    """A secret the admin entered, such as the model's API key, encrypted (app/vault.py,
    TECH_SPEC D42). It overrides the .env value of the setting it's named after."""

    __tablename__ = "app_secrets"

    name: Mapped[str] = mapped_column(String(64), primary_key=True)
    ciphertext: Mapped[str] = mapped_column(Text)
    hint: Mapped[str] = mapped_column(String(8))  # the last four characters, to recognize it
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_by: Mapped[uuid.UUID | None]


class ModelUsageRow(Base):
    """One model call or web search: who it was for, what it used, what it cost (review S1).

    Spend caps sum `cost_usd` per learner and for everyone per day; the usage report groups
    it by task, model and profile (D32 trials)."""

    __tablename__ = "model_usage"
    __table_args__ = (Index("model_usage_by_learner", "learner_id", "occurred_at"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    learner_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("learners.id", ondelete="SET NULL")
    )
    curriculum_id: Mapped[uuid.UUID | None]  # no foreign key: usage outlives deleted maps
    task: Mapped[str] = mapped_column(String(40))  # e.g. Lesson, CheckTurn, Research
    provider: Mapped[str] = mapped_column(String(16))
    model: Mapped[str] = mapped_column(String(100))
    profile: Mapped[str] = mapped_column(String(32))
    input_tokens: Mapped[int]
    output_tokens: Mapped[int]
    web_searches: Mapped[int] = mapped_column(default=0)
    cost_usd: Mapped[float]


class ActivityDayRow(Base):
    """How long a learner was actively using the app on a day (TECH_SPEC D70): minutes the
    browser reported while the app was in front of them and they'd recently done something.
    One row per learner per day, in the app's time zone; the engagement charts are built from
    these. Goes with the account, and expires after activity_retention_days."""

    __tablename__ = "activity_days"

    learner_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("learners.id", ondelete="CASCADE"), primary_key=True
    )
    day: Mapped[date] = mapped_column(Date, primary_key=True, index=True)
    minutes: Mapped[int] = mapped_column(default=0)
    last_ping_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class ReleaseRow(Base):
    """When each version of the API first started (TECH_SPEC D70): markers on the engagement
    charts, so a change in use can be set beside what shipped."""

    __tablename__ = "releases"

    version: Mapped[str] = mapped_column(String(40), primary_key=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class AgreementRow(Base):
    """Someone agreeing to a legal document (TECH_SPEC D67): which one, the version, a hash of
    its text, and when. Append-only, so it shows what covered their data at any time; it goes
    with the account. Nothing else is recorded (no address)."""

    __tablename__ = "agreements"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    learner_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("learners.id", ondelete="CASCADE"), index=True
    )
    document: Mapped[str] = mapped_column(String(40))  # app.legal.documents REGISTRY kind
    version: Mapped[str] = mapped_column(String(20))
    digest: Mapped[str] = mapped_column(String(64))  # sha256 of the file agreed to
    agreed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    context: Mapped[str] = mapped_column(String(16))  # "first_use" or "update"


class SecurityEventRow(Base):
    """Security-relevant events for audits (TECH_SPEC D27): accounts created, sign-ins,
    rejected tokens, limits reached, data moved or deleted. Never holds tokens or secrets."""

    __tablename__ = "security_events"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    kind: Mapped[str] = mapped_column(String(32), index=True)  # accounts.SecurityKind
    learner_id: Mapped[uuid.UUID | None] = mapped_column(index=True)
    details: Mapped[dict] = mapped_column(JSONB, default=dict)


class CurriculumRow(Base):
    __tablename__ = "curricula"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    # Null only for maps made before accounts existed; the first account claims them.
    owner_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("learners.id", ondelete="CASCADE"), index=True
    )
    topic: Mapped[str] = mapped_column(String(1000))  # what the learner asked for
    # A short name the model gives the map (D37); older maps fall back to the topic.
    title: Mapped[str | None] = mapped_column(String(120))
    version: Mapped[int] = mapped_column(default=1)
    # generating → draft (map ready for review) → active; or generating → failed
    status: Mapped[CurriculumStatus] = mapped_column(
        Enum(
            CurriculumStatus,
            native_enum=False,
            length=16,
            values_callable=lambda e: [m.value for m in e],
        ),
        default=CurriculumStatus.GENERATING,
    )
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # Background work (TECH_SPEC D31). Generation touches the heartbeat as concepts stream
    # in, so a map whose generation died (a crash, a restart) can be marked failed. Scoring
    # an older map claims it first, so two workers never score the same map.
    generation_heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    scoring_claimed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    # Learning path (TECH_SPEC D17)
    branch_mode: Mapped[str] = mapped_column(String(16), default="branch")  # engine.BranchMode
    # Where lesson resource links come from: "search" (built search links) or "model"
    # (specific URLs the model suggests). TECH_SPEC D23.
    resource_links: Mapped[str] = mapped_column(String(16), default="search")
    # How demanding lessons are (TECH_SPEC D28): domain.Complexity
    # New maps start at medium (feedback, TECH_SPEC D53); the learner changes it per map.
    complexity: Mapped[str] = mapped_column(String(8), default="medium", server_default="medium")
    # How due reviews are spread (TECH_SPEC D73): engine.ReviewMode, and at most this many a
    # day (null: no limit). The learner chooses both in the map's settings.
    review_mode: Mapped[str] = mapped_column(
        String(20), default="between_lessons", server_default="between_lessons"
    )
    review_limit: Mapped[int | None] = mapped_column(default=5, server_default="5")
    focus_concept: Mapped[str | None] = mapped_column(String(100))
    focus_area: Mapped[str | None] = mapped_column(String(100))
    # Prerequisites probed before teaching the focus concept: key -> known? (TECH_SPEC D19)
    probe_results: Mapped[dict[str, bool]] = mapped_column(JSONB, default=dict)

    concepts: Mapped[list[ConceptRow]] = relationship(
        order_by="ConceptRow.position", cascade="all, delete-orphan", passive_deletes=True
    )


class ConceptRow(Base):
    __tablename__ = "concepts"

    curriculum_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("curricula.id", ondelete="CASCADE"), primary_key=True
    )
    key: Mapped[str] = mapped_column(String(100), primary_key=True)
    position: Mapped[int]  # teaching order (stream order while generating)
    title: Mapped[str] = mapped_column(Text)
    area: Mapped[str] = mapped_column(String(100), default="Core")
    # Map-level scores (TECH_SPEC D24); null for maps made before scores existed, until the
    # one-time backfill fills them in.
    importance: Mapped[int | None]
    goal_relevance: Mapped[int | None]
    summary: Mapped[str] = mapped_column(Text)
    why_it_matters: Mapped[str] = mapped_column(Text)
    prerequisites: Mapped[list[str]] = mapped_column(JSONB)


class ConceptStateRow(Base):
    """Persisted engine.ConceptState for one concept."""

    __tablename__ = "concept_states"
    __table_args__ = (_concept_fk(),)

    curriculum_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    concept_key: Mapped[str] = mapped_column(String(100), primary_key=True)
    standing: Mapped[str] = mapped_column(String(16))  # engine.Standing
    mastery: Mapped[float] = mapped_column(Float)
    attempts: Mapped[int]
    last_seen: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # The review schedule's memory of it (engine.Memory, TECH_SPEC D73): all set once it's
    # been learned, all null before.
    next_review: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_review: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    review_stability: Mapped[float | None]  # FSRS: days until recall falls to 90%
    review_difficulty: Mapped[float | None]  # FSRS: 1 (easy) to 10
    priority_adjustment: Mapped[float] = mapped_column(Float, default=1.0)


class LessonRow(Base):
    """One learning session on a concept: an optional lesson, then a check conversation.

    `reason` (engine.Reason) says why: new/continue lessons teach first; review, verify and
    probe sessions are a check only (explanation/example empty). At most one session per
    curriculum is open at a time, enforced by a partial unique index.
    """

    __tablename__ = "lessons"
    __table_args__ = (
        _concept_fk(),
        Index(
            "one_open_lesson_per_curriculum",
            "curriculum_id",
            unique=True,
            postgresql_where=text("finished_at IS NULL"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    curriculum_id: Mapped[uuid.UUID]
    concept_key: Mapped[str] = mapped_column(String(100))
    reason: Mapped[str] = mapped_column(String(16))
    explanation: Mapped[str | None] = mapped_column(Text)
    example: Mapped[str | None] = mapped_column(Text)
    new_terms: Mapped[list[str]] = mapped_column(JSONB)
    gaps: Mapped[list[str]] = mapped_column(JSONB, default=list)  # uncovered prerequisites
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    # The conversation: [{"role": "tutor" | "learner", "text": ..., "mode": "answer" | "ask"}].
    # "answer" messages are the knowledge check, in rounds (a question, the learner's
    # answers, follow-ups); "ask" messages are the learner's own questions (TECH_SPEC D21).
    messages: Mapped[list[dict[str, str]]] = mapped_column(JSONB)
    follow_ups: Mapped[int] = mapped_column(default=0)  # in the current round
    round_start: Mapped[int] = mapped_column(default=0)  # index of the round's first message
    # False once a lesson is passed and the learner hasn't asked for another question yet
    # (they choose "More questions" or "Next lesson"; TECH_SPEC D34).
    question_open: Mapped[bool] = mapped_column(default=True, server_default=text("true"))
    why: Mapped[str] = mapped_column(Text, default="")  # learning.WhyCode: why it was picked
    # Sources the lesson and its replies cite, in citation-number order: [{url, title,
    # excerpts}] (TECH_SPEC D33). Empty when citations are off.
    sources: Mapped[list[dict]] = mapped_column(JSONB, default=list, server_default="[]")
    # The web search for them failed, so the lesson was written without (D88).
    sources_failed: Mapped[bool] = mapped_column(default=False, server_default=text("false"))
    # Practice ideas and links for further reading, generated on first request (TECH_SPEC D23)
    resources: Mapped[dict | None] = mapped_column(JSONB)
    score: Mapped[float | None]
    misconceptions: Mapped[list[str] | None] = mapped_column(JSONB)
    passed: Mapped[bool | None]
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Optimistic locking for the conversation (TECH_SPEC D31): a reply reads it, calls the
    # model, then writes only if it's unchanged (under SELECT ... FOR UPDATE) and bumps it,
    # so two replies racing on one lesson can't overwrite each other's messages.
    version: Mapped[int] = mapped_column(default=1, server_default="1")
    # The map's level when the lesson was written; a rewrite brings it up to date (D54).
    level: Mapped[str | None] = mapped_column(String(8))
    # Its check so far (TECH_SPEC D65; app/learning/checks.py): {"points": [key points],
    # "rounds": [{"point", "score"}], "questions": [every question it asked]}. Empty for
    # quick checks and for lessons from before key points.
    check_progress: Mapped[dict] = mapped_column(JSONB, default=dict, server_default="{}")
    # The message the latest rewrite came before: the chat marks it there (D54).
    rewritten_at: Mapped[int | None]


class ParkedQuestionRow(Base):
    """A question that jumped ahead; released into the lesson for its concept."""

    __tablename__ = "parked_questions"
    __table_args__ = (_concept_fk(),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    curriculum_id: Mapped[uuid.UUID]
    concept_key: Mapped[str] = mapped_column(String(100))
    question: Mapped[str] = mapped_column(Text)
    short_answer: Mapped[str] = mapped_column(Text)
    asked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    released_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AuditEventRow(Base):
    """What the app did and why, for debugging odd behavior (TECH_SPEC D20).

    Not linked by foreign keys: events outlive deleted curricula and lessons. Purged after
    AUDIT_RETENTION_DAYS, except dev notes that haven't been resolved.
    """

    __tablename__ = "audit_events"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    kind: Mapped[str] = mapped_column(String(32), index=True)  # see app.audit.Kind
    summary: Mapped[str] = mapped_column(Text)
    request_id: Mapped[str | None] = mapped_column(String(36), index=True)
    curriculum_id: Mapped[uuid.UUID | None] = mapped_column(index=True)
    lesson_id: Mapped[uuid.UUID | None]
    learner_id: Mapped[uuid.UUID | None] = mapped_column(index=True)  # whose request
    duration_ms: Mapped[int | None]
    data: Mapped[dict] = mapped_column(JSONB, default=dict)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AssessmentRow(Base):
    """A placement conversation: the tutor gauges the learner's level and places them on the
    map (TECH_SPEC D22). At most one open per curriculum."""

    __tablename__ = "assessments"
    __table_args__ = (
        Index(
            "one_open_assessment_per_curriculum",
            "curriculum_id",
            unique=True,
            postgresql_where=text("finished_at IS NULL"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    curriculum_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("curricula.id", ondelete="CASCADE"), index=True
    )
    messages: Mapped[list[dict[str, str]]] = mapped_column(JSONB)  # [{"role", "text"}]
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    level: Mapped[str | None] = mapped_column(Text)  # e.g. "Comfortable with the basics"
    summary: Mapped[str | None] = mapped_column(Text)  # where they'll start, and why
    placed: Mapped[list[str]] = mapped_column(JSONB, default=list)  # concepts judged known


class StudyEventRow(Base):
    """One learner message in a session, for the learning gauge (TECH_SPEC D26).

    Kept apart from the audit trail: the gauge is a product feature and needs history that
    outlives audit retention. The reading at the time is stored so zones can later be
    checked against retention (`python -m app.learning.load_report`).
    """

    __tablename__ = "study_events"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    curriculum_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("curricula.id", ondelete="CASCADE"), index=True
    )
    lesson_id: Mapped[uuid.UUID | None]
    concept_key: Mapped[str] = mapped_column(String(100))
    kind: Mapped[str] = mapped_column(String(16))  # "answer" or "ask"
    reason: Mapped[str] = mapped_column(String(16))  # the session's engine.Reason
    mastered_before: Mapped[bool]  # the concept was already passed
    score: Mapped[float | None]  # set when a check round was graded
    latency_ms: Mapped[int | None]  # question shown → first keystroke (visible time)
    load: Mapped[float | None]  # the gauge just before this message
    zone: Mapped[str | None] = mapped_column(String(8))


class FeedbackRow(Base):
    """What a learner told us (TECH_SPEC D29): praise, problems, ideas.

    They choose how much context comes with it: none (just the note), anonymous (the screen
    and learning state, nothing they typed, no identity) or full (everything, so we can
    reproduce and follow up). Product data: kept until dealt with, not on audit retention.
    """

    __tablename__ = "feedback"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    text: Mapped[str] = mapped_column(Text)
    page: Mapped[str] = mapped_column(String(300))
    context_level: Mapped[str] = mapped_column(String(16))  # domain.FeedbackContext
    # Only with full context: who and where, to follow up and to replay the audit trail.
    learner_id: Mapped[uuid.UUID | None]
    curriculum_id: Mapped[uuid.UUID | None]
    lesson_id: Mapped[uuid.UUID | None]
    context: Mapped[dict] = mapped_column(JSONB, default=dict)  # snapshot at the chosen level
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AdvisorMessageRow(Base):
    """One message in a course's conversation with the course advisor (TECH_SPEC D59)."""

    __tablename__ = "advisor_messages"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    curriculum_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("curricula.id", ondelete="CASCADE"), index=True
    )
    role: Mapped[str] = mapped_column(String(10))  # learner | advisor
    text: Mapped[str] = mapped_column(Text)
    concepts: Mapped[list[str]] = mapped_column(JSONB, default=list, server_default="[]")
    # What the answer cites, in citation-number order (D33).
    sources: Mapped[list[dict]] = mapped_column(JSONB, default=list, server_default="[]")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class CourseShareRow(Base):
    """A copy of a map offered to someone by email (TECH_SPEC D60): a snapshot of its ideas
    when shared, so the sharer's own map can change or go meanwhile."""

    __tablename__ = "course_shares"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    from_learner_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("learners.id", ondelete="CASCADE"), index=True
    )
    source_curriculum_id: Mapped[uuid.UUID | None] = mapped_column(index=True)  # may be gone
    to_email: Mapped[str] = mapped_column(String(320), index=True)  # lower-case
    topic: Mapped[str] = mapped_column(String(1000))
    title: Mapped[str | None] = mapped_column(String(120))
    concepts: Mapped[list[dict]] = mapped_column(JSONB)  # ConceptRow fields, in order
    status: Mapped[str] = mapped_column(String(10))  # pending | accepted | declined | withdrawn
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    copy_curriculum_id: Mapped[uuid.UUID | None]  # the recipient's copy, once accepted
