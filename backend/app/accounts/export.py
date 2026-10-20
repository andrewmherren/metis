"""Everything the app holds about one account, as one JSON document (TECH_SPEC D52).

GDPR's rights of access and portability (articles 15 and 20): a learner can download their
own data in a machine-readable form. Rows are written out whole, column by column, so data
added to these tables later is included without changing this.

Left out: secrets and links that only matter to the app (the anonymous cookie's hash, the
sign-in provider's issuer, email links' token hashes), and other people's data.
"""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.models import (
    ActivityDayRow,
    AdvisorMessageRow,
    AgreementRow,
    AssessmentRow,
    AuditEventRow,
    Base,
    ConceptRow,
    ConceptStateRow,
    CurriculumRow,
    FeedbackRow,
    LearnerRow,
    LessonRow,
    ModelUsageRow,
    ParkedQuestionRow,
    SecurityEventRow,
    StudyEventRow,
)

_NOT_EXPORTED = {"anonymous_token_hash", "oidc_issuer", "merged_into"}

# Per-map tables, by their curriculum_id.
_MAP_TABLES: dict[str, Any] = {
    "concepts": ConceptRow,
    "progress": ConceptStateRow,
    "lessons": LessonRow,
    "parked_questions": ParkedQuestionRow,
    "assessments": AssessmentRow,
    "study_events": StudyEventRow,
    "advisor": AdvisorMessageRow,  # the course advisor conversation (D59)
}


def personal_data(session: Session, learner_id: uuid.UUID, now: datetime) -> dict[str, Any]:
    learner = session.get(LearnerRow, learner_id)
    if learner is None:
        raise LookupError(learner_id)
    maps = list(session.scalars(select(CurriculumRow).where(CurriculumRow.owner_id == learner_id)))
    map_ids = [m.id for m in maps]

    def rows(model: Any, *conditions: Any) -> list[dict[str, Any]]:
        return [_row(r) for r in session.scalars(select(model).where(*conditions))]

    return {
        "exported_at": now.isoformat(),
        "about": (
            "Everything this app holds about your account: your settings, your maps with "
            "their lessons and progress, notes you sent, your security log, the activity log "
            "your setting allowed, minutes you used it each day, and what your use of the AI "
            "models cost."
        ),
        "account": _row(learner),
        "maps": [
            {
                **_row(m),
                **{
                    name: rows(model, model.curriculum_id == m.id)
                    for name, model in _MAP_TABLES.items()
                },
            }
            for m in maps
        ],
        "feedback": rows(FeedbackRow, FeedbackRow.learner_id == learner_id),
        "security_log": rows(SecurityEventRow, SecurityEventRow.learner_id == learner_id),
        "agreements": rows(AgreementRow, AgreementRow.learner_id == learner_id),  # D67
        "minutes_used_per_day": rows(ActivityDayRow, ActivityDayRow.learner_id == learner_id),
        "activity_log": rows(
            AuditEventRow,
            or_(AuditEventRow.learner_id == learner_id, AuditEventRow.curriculum_id.in_(map_ids)),
        ),
        "model_usage": rows(ModelUsageRow, ModelUsageRow.learner_id == learner_id),
    }


def _row(row: Base) -> dict[str, Any]:
    return {
        column.key: getattr(row, column.key)
        for column in row.__table__.columns
        if column.key not in _NOT_EXPORTED
    }
