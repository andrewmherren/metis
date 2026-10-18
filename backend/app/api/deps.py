from datetime import UTC, datetime
from functools import lru_cache
from typing import Annotated

from fastapi import Depends
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_session, session_factory
from app.learning import (
    Assessments,
    Clock,
    Curricula,
    CurriculumGenerator,
    CurriculumScorer,
    LearningGauge,
    LearningPolicies,
    Lessons,
    Path,
    SessionFactory,
    Tangents,
    build_policies,
)
from app.learning.base import UseCase
from app.tutor import Tutor
from app.tutor.factory import build_tutor


@lru_cache
def get_tutor() -> Tutor:
    return build_tutor(get_settings())


@lru_cache
def get_policies() -> LearningPolicies:
    """Every swappable rule, built from settings once (code review #9)."""
    return build_policies(get_settings())


def get_clock() -> Clock:
    return lambda: datetime.now(UTC)


def get_session_factory() -> SessionFactory:
    """For work that outlives the request (background generation)."""
    return session_factory()


def _use_case[T: UseCase](cls: type[T]):
    def build(
        session: Annotated[Session, Depends(get_session)],
        tutor: Annotated[Tutor, Depends(get_tutor)],
        clock: Annotated[Clock, Depends(get_clock)],
        policies: Annotated[LearningPolicies, Depends(get_policies)],
    ) -> T:
        return cls(session, tutor, clock, policies)

    return build


def get_generator(
    factory: Annotated[SessionFactory, Depends(get_session_factory)],
    tutor: Annotated[Tutor, Depends(get_tutor)],
    clock: Annotated[Clock, Depends(get_clock)],
) -> CurriculumGenerator:
    return CurriculumGenerator(factory, tutor, clock)


def get_scorer(
    factory: Annotated[SessionFactory, Depends(get_session_factory)],
    tutor: Annotated[Tutor, Depends(get_tutor)],
    clock: Annotated[Clock, Depends(get_clock)],
) -> CurriculumScorer:
    return CurriculumScorer(factory, tutor, clock)


CurriculaDep = Annotated[Curricula, Depends(_use_case(Curricula))]
PathDep = Annotated[Path, Depends(_use_case(Path))]
LessonsDep = Annotated[Lessons, Depends(_use_case(Lessons))]
AssessmentsDep = Annotated[Assessments, Depends(_use_case(Assessments))]
TangentsDep = Annotated[Tangents, Depends(_use_case(Tangents))]
GaugeDep = Annotated[LearningGauge, Depends(_use_case(LearningGauge))]
Generator = Annotated[CurriculumGenerator, Depends(get_generator)]
Scorer = Annotated[CurriculumScorer, Depends(get_scorer)]
