"""A lesson's check progress as stored (`LessonRow.check_progress`, TECH_SPEC D65): its key
points, its graded rounds, and every question it asked. The decisions are the engine's
CheckPolicy; this only reads and writes the JSON."""

from app.engine import MAX_KEY_POINTS, GradedRound, LessonCheck
from app.models import LessonRow


def key_points(points: list[str]) -> list[str]:
    """What the lesson writer listed, cleaned: no blanks, at most MAX_KEY_POINTS."""
    return [p.strip() for p in points if p.strip()][:MAX_KEY_POINTS]


def new_progress(points: list[str], first_question: str) -> dict:
    return {"points": key_points(points), "rounds": [], "questions": [first_question]}


def lesson_check(lesson: LessonRow) -> LessonCheck:
    stored = lesson.check_progress or {}
    return LessonCheck(
        points=tuple(stored.get("points", ())),
        rounds=tuple(
            GradedRound(r.get("point"), float(r.get("score", 0.0)))
            for r in stored.get("rounds", ())
        ),
    )


def questions_asked(lesson: LessonRow) -> list[str]:
    return list((lesson.check_progress or {}).get("questions", ()))


def record_round(lesson: LessonRow, graded: GradedRound) -> None:
    stored = lesson.check_progress or {}
    rounds = [*stored.get("rounds", ()), {"point": graded.point, "score": graded.score}]
    lesson.check_progress = {**stored, "rounds": rounds}


def record_question(lesson: LessonRow, question: str) -> None:
    stored = lesson.check_progress or {}
    lesson.check_progress = {**stored, "questions": [*stored.get("questions", ()), question]}
