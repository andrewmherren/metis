from datetime import UTC, datetime
from functools import lru_cache
from typing import Annotated

from fastapi import Depends
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import SessionLocal, get_session
from app.engine import load_gauge
from app.learning import CurriculumGenerator, CurriculumScorer, LearningService, SessionFactory
from app.tutor import Tutor
from app.tutor.factory import build_tutor


@lru_cache
def get_tutor() -> Tutor:
    return build_tutor(get_settings())


def get_clock():
    return lambda: datetime.now(UTC)


def get_session_factory() -> SessionFactory:
    """For work that outlives the request (background generation)."""
    return SessionLocal


def get_service(
    session: Annotated[Session, Depends(get_session)],
    tutor: Annotated[Tutor, Depends(get_tutor)],
    clock: Annotated[object, Depends(get_clock)],
) -> LearningService:
    settings = get_settings()
    return LearningService(
        session,
        tutor,
        clock,
        verify_every_n_lessons=settings.verify_every_n_lessons,
        max_follow_ups=settings.max_check_follow_ups,
        max_probes=settings.max_probes,
        retrieve_every_n_lessons=settings.retrieve_every_n_lessons,
        gauge=load_gauge(settings.load_gauge, settings.daily_study_minutes),
    )


def get_generator(
    session_factory: Annotated[SessionFactory, Depends(get_session_factory)],
    tutor: Annotated[Tutor, Depends(get_tutor)],
) -> CurriculumGenerator:
    return CurriculumGenerator(session_factory, tutor)


def get_scorer(
    session_factory: Annotated[SessionFactory, Depends(get_session_factory)],
    tutor: Annotated[Tutor, Depends(get_tutor)],
) -> CurriculumScorer:
    return CurriculumScorer(session_factory, tutor)


Service = Annotated[LearningService, Depends(get_service)]
Scorer = Annotated[CurriculumScorer, Depends(get_scorer)]
Generator = Annotated[CurriculumGenerator, Depends(get_generator)]
