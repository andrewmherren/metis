"""Feedback from learners, with the context they chose to share (TECH_SPEC D29)."""

import re
import uuid
from typing import Any

from app.domain import FeedbackContext
from app.learning.base import UseCase
from app.learning.curricula import MAX_TEXT_LENGTH, Curricula, clean
from app.learning.errors import NotFound
from app.models import FeedbackRow

MAX_PAGE_LENGTH = 300
_UUID = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")


class Feedback(UseCase):
    def submit(
        self,
        text: str,
        page: str,
        level: FeedbackContext,
        curriculum_id: uuid.UUID | None = None,
        lesson_id: uuid.UUID | None = None,
        client: dict[str, Any] | None = None,
    ) -> int:
        """Save a note; returns its id. Context is captured once, at the level chosen."""
        text = clean(text, "Feedback", MAX_TEXT_LENGTH)
        # Ids from the client are kept only once they're shown to be this learner's own: a
        # stored id pulls that map's audit timeline into `review note` (review S11).
        owned = curriculum_id is not None and self._owns(curriculum_id, lesson_id)
        if not owned:
            curriculum_id = lesson_id = None
        context: dict[str, Any] = {}
        if level is not FeedbackContext.NONE:
            context["client"] = client or {}
            if curriculum_id is not None:
                context["snapshot"] = self._snapshot(curriculum_id)
            if level is FeedbackContext.ANONYMOUS:
                context = anonymize(context)
        full = level is FeedbackContext.FULL
        row = FeedbackRow(
            created_at=self._clock(),
            text=text,
            # Below Full, the page without its ids: a map's id leads to its owner.
            page=(page if full else _UUID.sub("<id>", page))[:MAX_PAGE_LENGTH],
            context_level=level.value,
            learner_id=self._owner if full else None,
            curriculum_id=curriculum_id if full else None,
            lesson_id=lesson_id if full else None,
            context=context,
        )
        self._session.add(row)
        self._session.commit()
        return row.id

    def _owns(self, curriculum_id: uuid.UUID, lesson_id: uuid.UUID | None) -> bool:
        try:
            self._map(curriculum_id, active=False)
            if lesson_id is not None:
                lesson = self._repo.lesson(lesson_id)
                return lesson.curriculum_id == curriculum_id
        except NotFound:
            return False
        return True

    def _snapshot(self, curriculum_id: uuid.UUID) -> dict[str, Any]:
        try:  # only the learner's own maps
            return self._sibling(Curricula).snapshot(curriculum_id)
        except NotFound:
            return {"error": "map not found"}


# What the learner wrote: dropped from anonymous feedback, keeping only its shape.
_LEARNER_TEXT = {"topic", "text", "messages"}
_IDENTIFIERS = {"curriculumId", "lessonId", "lesson_id", "curriculum_id"}


def anonymize(value: Any, key: str | None = None) -> Any:
    """Keep the app's state; drop anything the learner typed and anything that identifies
    them or their maps (TECH_SPEC D29)."""
    if key in _IDENTIFIERS:
        return None
    if key in _LEARNER_TEXT:
        if isinstance(value, list):
            return [anonymize(item) for item in value]
        return f"[{len(value)} chars]" if isinstance(value, str) else value
    if isinstance(value, dict):
        return {k: anonymize(v, k) for k, v in value.items() if k not in _IDENTIFIERS}
    if isinstance(value, list):
        return [anonymize(item) for item in value]
    return value
