"""Build the plain views (app/learning/views.py) from rows and engine state."""

from datetime import datetime

from app.domain import Complexity, ConceptStatus, CurriculumStatus
from app.engine import (
    CheckPolicy,
    ConceptGraph,
    LearnerModel,
    Reason,
    ReviewMode,
    SessionPolicy,
    Standing,
    is_quick_check,
    lessons_to_goal,
    priorities,
    recommended_lessons_to_goal,
)
from app.learning.checks import lesson_check
from app.learning.repository import messages
from app.learning.views import (
    AssessmentView,
    CitedSource,
    ConceptView,
    CurriculumSummaryView,
    CurriculumView,
    SessionView,
    UpNext,
    WhyCode,
)
from app.models import AssessmentRow, CurriculumRow, LessonRow
from app.urls import safe_url

MAX_ASSESSMENT_QUESTIONS = 5  # a brief placement conversation (TECH_SPEC D22)


def status(graph: ConceptGraph, learner: LearnerModel, key: str) -> ConceptStatus:
    standing = learner.standing(key)
    if standing is Standing.NEW:
        return "available" if graph.is_unlocked(key, learner.cleared()) else "locked"
    return standing.value  # type: ignore[return-value]


def concept_views(graph: ConceptGraph, learner: LearnerModel, now: datetime) -> list[ConceptView]:
    scores = priorities(graph, learner)
    return [
        ConceptView(
            key=c.id,
            title=c.title,
            area=c.area,
            summary=c.summary,
            why_it_matters=c.why_it_matters,
            prerequisites=sorted(c.prerequisites),
            status=status(graph, learner, c.id),
            mastery=learner.state(c.id).mastery,
            review_due=learner.standing(c.id) is Standing.PASSED
            and learner.is_due_for_review(c.id, now),
            importance=c.importance,
            goal_relevance=c.goal_relevance,
            priority=scores[c.id],
        )
        for c in graph
    ]


def summary_view(curriculum: CurriculumRow) -> CurriculumSummaryView:
    return CurriculumSummaryView(
        curriculum.id,
        curriculum.topic,
        curriculum.title or curriculum.topic,
        curriculum.status,
        curriculum.created_at,
    )


def curriculum_view(
    curriculum: CurriculumRow,
    graph: ConceptGraph | None,
    learner: LearnerModel | None,
    current_concept: str | None,
    now: datetime,
) -> CurriculumView:
    """A map. Without a graph (still generating, or failed) concepts are shown as streamed."""
    if graph is None or learner is None:
        concepts = _raw_concept_views(curriculum)
        to_goal = recommended = None
    else:
        concepts = concept_views(graph, learner, now)
        to_goal = lessons_to_goal(graph, learner)
        recommended = recommended_lessons_to_goal(graph, learner, priorities(graph, learner))
    return CurriculumView(
        id=curriculum.id,
        topic=curriculum.topic,
        title=curriculum.title or curriculum.topic,
        status=curriculum.status,
        created_at=curriculum.created_at,
        error=curriculum.error,
        branch_mode=curriculum.branch_mode,  # type: ignore[arg-type]
        resource_links=curriculum.resource_links,  # type: ignore[arg-type]
        complexity=Complexity(curriculum.complexity),
        review_mode=ReviewMode(curriculum.review_mode),
        review_limit=curriculum.review_limit,
        focus_concept=curriculum.focus_concept,
        current_concept=current_concept,
        concepts=concepts,
        lessons_to_goal=to_goal,
        recommended_to_goal=recommended,
        needs_scoring=needs_scoring(curriculum),
    )


def needs_scoring(curriculum: CurriculumRow) -> bool:
    """Maps made before importance scores existed get scored once (TECH_SPEC D24)."""
    return curriculum.status in (CurriculumStatus.DRAFT, CurriculumStatus.ACTIVE) and any(
        row.importance is None for row in curriculum.concepts
    )


def _raw_concept_views(curriculum: CurriculumRow) -> list[ConceptView]:
    """Concepts as they stand mid-generation: not necessarily a valid graph yet."""
    return [
        ConceptView(
            key=row.key,
            title=row.title,
            area=row.area,
            summary=row.summary,
            why_it_matters=row.why_it_matters,
            prerequisites=list(row.prerequisites),
            status="locked" if row.prerequisites else "available",
            mastery=0.0,
            review_due=False,
            importance=row.importance or 3,
            goal_relevance=row.goal_relevance if row.goal_relevance is not None else 3,
            priority=0.0,
        )
        for row in curriculum.concepts
    ]


def session_view(
    lesson: LessonRow,
    graph: ConceptGraph,
    learner: LearnerModel,
    policy: SessionPolicy,
    checks: CheckPolicy,
    up_next: UpNext | None = None,
) -> SessionView:
    reason = Reason(lesson.reason)
    standing = learner.standing(lesson.concept_key)
    check = lesson_check(lesson)
    passed = standing is Standing.PASSED
    progress = (
        None if is_quick_check(reason) or passed or lesson.finished_at else checks.progress(check)
    )
    return SessionView(
        id=lesson.id,
        concept_key=lesson.concept_key,
        reason=reason,
        why=WhyCode(lesson.why) if lesson.why in WhyCode else None,
        why_area=graph[lesson.concept_key].area if lesson.concept_key in graph else "",
        explanation=lesson.explanation,
        example=lesson.example,
        new_terms=list(lesson.new_terms),
        gaps=list(lesson.gaps),
        sources=[
            # Checked again on the way out, whatever stored them (review S15).
            CitedSource(n, safe_url(source["url"]) or "", source["title"])
            for n, source in enumerate(lesson.sources, 1)
        ],
        sources_failed=lesson.sources_failed,
        messages=messages(lesson.messages),
        finished=lesson.finished_at is not None,
        question_open=lesson.finished_at is None and lesson.question_open,
        # The meter: as the check policy sees it (D65), full once the idea is passed.
        confidence=1.0
        if passed
        else checks.understanding(check, policy.confidence(learner, lesson.concept_key)),
        question_number=progress.question if progress else None,
        questions=progress.of if progress else None,
        is_quick_check=is_quick_check(reason),
        can_advance=policy.can_advance(reason, standing),
        can_move_on=lesson.finished_at is None and policy.can_move_on(reason, standing),
        up_next=up_next,
        level=Complexity(lesson.level) if lesson.level in set(Complexity) else None,
        rewritten_at=lesson.rewritten_at,
    )


def assessment_view(row: AssessmentRow) -> AssessmentView:
    return AssessmentView(
        id=row.id,
        messages=messages(row.messages),
        finished=row.finished_at is not None,
        questions_left=questions_left(row),
        level=row.level,
        summary=row.summary,
        placed=list(row.placed),
    )


def questions_asked(row: AssessmentRow) -> int:
    return sum(m["role"] == "tutor" for m in row.messages)


def questions_left(row: AssessmentRow) -> int:
    return 0 if row.finished_at else max(0, MAX_ASSESSMENT_QUESTIONS - questions_asked(row))
