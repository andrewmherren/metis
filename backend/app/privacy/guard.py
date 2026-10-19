"""Asking before personal information goes out (TECH_SPEC D62).

Each route that sends a learner's own words on (to the model, or to the team as a feedback
note) calls `PersonalInfo.check` first. If the scanners find something, the request is
refused with what was found and the text without it, and the browser asks the learner:
cancel, send without it, or send anyway. Their answer comes back on the resent request and
goes in the security log, with the kinds found but never the text.

The deep check (layer 2) only runs for learners with its feature flag, which is off until
an admin turns it on. Names it finds are dropped when they're part of the course itself
(a lesson on Newton's laws names Newton), and for topics altogether ("the life of Marie
Curie" is a subject, not a person's details).
"""

import logging
import uuid
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.accounts import Principal, SecurityKind, record_security
from app.accounts.features import Feature, has
from app.config import Settings
from app.errors import AppError, ErrorCode
from app.learning.base import Clock
from app.models import AssessmentRow, ConceptRow, CurriculumRow, LessonRow
from app.privacy.scanners import (
    PRIORITY,
    Finding,
    Kind,
    NoScanner,
    PatternScanner,
    Scanner,
    comprehend_scanner,
    redact,
    without_overlaps,
)

logger = logging.getLogger(__name__)

# Where the text was going to; the browser words its question from this.
Where = Literal["topic", "lesson", "question", "advisor", "assessment", "feedback"]
Choice = Literal["send", "removed", "cancel"]

_COURSE_KINDS = {Kind.NAME, Kind.ADDRESS}  # what the course's own text can explain away


class PersonalInfoFound(AppError):
    """Personal information in a learner's text, not yet confirmed (409)."""

    def __init__(self, where: Where, field: str, kinds: list[Kind], redacted: str) -> None:
        super().__init__(ErrorCode.PERSONAL_INFO_FOUND)
        self.found = {"where": where, "field": field, "kinds": kinds, "redacted": redacted}


@dataclass(frozen=True)
class Scanners:
    basic: Scanner = field(default_factory=NoScanner)  # layer 1, for everyone
    deep: Scanner = field(default_factory=NoScanner)  # layer 2, behind its flag


def build_scanners(settings: Settings) -> Scanners:
    return Scanners(
        basic=PatternScanner() if settings.personal_info_check == "patterns" else NoScanner(),
        deep=_deep_scanner(settings),
    )


def _deep_scanner(settings: Settings) -> Scanner:
    """The deep check, or none if it can't start: it's optional, and must never stop a
    learner's message (a missing region once failed every checked request)."""
    if settings.personal_info_deep_check != "comprehend":
        return NoScanner()
    try:
        return comprehend_scanner(settings.aws_region)
    except Exception:
        logger.exception("deep personal-info check unavailable; continuing without it")
        return NoScanner()


@dataclass(frozen=True)
class Decision:
    """The learner's answer, sent back with the text: what they chose for which kinds."""

    choice: Literal["send", "removed"]
    kinds: list[Kind]


class PersonalInfo:
    def __init__(
        self, session: Session, clock: Clock, principal: Principal, scanners: Scanners
    ) -> None:
        self._session, self._clock = session, clock
        self._principal, self._scanners = principal, scanners

    def check(
        self,
        text: str,
        *,
        field: str,
        where: Where,
        decision: Decision | None = None,
        curriculum_id: uuid.UUID | None = None,
        lesson_id: uuid.UUID | None = None,
        assessment_id: uuid.UUID | None = None,
    ) -> None:
        """Returns if the text may go; raises PersonalInfoFound if the learner should be asked.

        With a decision, the learner has been asked: it's recorded, and the text goes."""
        if decision is not None:
            self._record(where, decision.choice, decision.kinds)
            return
        findings = self._scanners.basic.scan(text)
        if has(self._session, self._principal, Feature.PERSONAL_INFO_DEEP_CHECK):
            deep = self._scanners.deep.scan(text)
            if any(f.kind in _COURSE_KINDS for f in deep):
                known = (
                    ""
                    if where == "topic"
                    else self._course_text(curriculum_id, lesson_id, assessment_id)
                )
                deep = [f for f in deep if not _explained(f, text, where, known)]
            findings += deep
        findings = without_overlaps(findings)
        if findings:
            raise PersonalInfoFound(where, field, _kinds(findings), redact(text, findings))

    def cancelled(self, where: Where, kinds: Iterable[Kind]) -> None:
        """The learner was asked and kept the text to themselves."""
        self._record(where, "cancel", list(kinds))

    def _record(self, where: Where, choice: Choice, kinds: list[Kind]) -> None:
        record_security(
            self._session,
            SecurityKind.PERSONAL_INFO_CHECKED,
            self._principal.learner_id,
            self._clock(),
            where=where,
            choice=choice,
            kinds=[k.value for k in _ordered(kinds)],
        )
        self._session.commit()

    def _course_text(
        self,
        curriculum_id: uuid.UUID | None,
        lesson_id: uuid.UUID | None,
        assessment_id: uuid.UUID | None,
    ) -> str:
        """What the course itself says, casefolded: the map's topic and idea titles, and the
        open lesson's text and the tutor's side of its conversation. Only the learner's own."""
        if lesson_id is not None:
            lesson = self._session.get(LessonRow, lesson_id)
            if lesson is None:
                return ""
            curriculum_id = lesson.curriculum_id
            parts = [lesson.explanation or "", lesson.example or ""]
            parts += [m.get("text", "") for m in lesson.messages if m.get("role") == "tutor"]
        else:
            parts = []
        if assessment_id is not None:
            curriculum_id = self._session.scalar(
                select(AssessmentRow.curriculum_id).where(AssessmentRow.id == assessment_id)
            )
        curriculum = self._session.get(CurriculumRow, curriculum_id) if curriculum_id else None
        if curriculum is None or curriculum.owner_id != self._principal.learner_id:
            return ""
        parts += [curriculum.topic, curriculum.title or ""]
        parts += self._session.scalars(
            select(ConceptRow.title).where(ConceptRow.curriculum_id == curriculum.id)
        )
        return "\n".join(parts).casefold()


def _explained(finding: Finding, text: str, where: Where, known: str) -> bool:
    """A name or address the course itself mentions, or any name in a topic."""
    if finding.kind not in _COURSE_KINDS:
        return False
    return where == "topic" or finding.text_in(text).casefold() in known


def _ordered(kinds: Iterable[Kind]) -> list[Kind]:
    return sorted(set(kinds), key=PRIORITY.index)


def _kinds(findings: Iterable[Finding]) -> list[Kind]:
    return _ordered(f.kind for f in findings)
