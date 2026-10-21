"""Use cases built straight on a session, with a drawn and approved map to work on."""

from contextlib import nullcontext

import pytest

from app.accounts import Learners
from app.learning import Curricula, CurriculumGenerator, LearningPolicies
from app.llm.profiles import PROFILES, TaskModels, TierModels
from app.tutor import Tutor


@pytest.fixture
def tutor(llm) -> Tutor:
    return Tutor(llm, TaskModels(PROFILES["mixed"], TierModels("s", "f")))


@pytest.fixture
def principal(session, clock):
    return Learners(session, clock, None).create_anonymous()[0]


@pytest.fixture
def make(session, tutor, clock, principal):
    def make(cls):
        return cls(session, tutor, clock, LearningPolicies(), principal)

    return make


@pytest.fixture
def curriculum_id(session, tutor, clock, make):
    view = make(Curricula).start("stock investing")
    CurriculumGenerator(lambda: nullcontext(session), tutor, clock).run(view.id)
    make(Curricula).approve(view.id, "branch")
    return view.id
