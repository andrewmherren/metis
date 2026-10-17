from datetime import UTC, datetime
from functools import lru_cache
from typing import Annotated

from fastapi import Depends
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_session
from app.learning import LearningService
from app.tutor import Tutor
from app.tutor.factory import build_tutor


@lru_cache
def get_tutor() -> Tutor:
    return build_tutor(get_settings())


def get_clock():
    return lambda: datetime.now(UTC)


def get_service(
    session: Annotated[Session, Depends(get_session)],
    tutor: Annotated[Tutor, Depends(get_tutor)],
    clock: Annotated[object, Depends(get_clock)],
) -> LearningService:
    return LearningService(session, tutor, clock)


Service = Annotated[LearningService, Depends(get_service)]
