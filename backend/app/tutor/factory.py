"""Builds tutors: one model connection, and a tutor per learner on that learner's profile."""

import uuid

from app.audit.llm import AuditedLLM, AuditedResearcher
from app.config import Settings
from app.llm import StructuredLLM
from app.llm.factory import build_llm, build_researcher, tier_models
from app.llm.profiles import ProfileAssignment, TaskModels, TierModels, profile_assignment
from app.llm.research import NoResearch, Researcher
from app.tutor.fake_llm import FakeResearcher, FakeTutorLLM
from app.tutor.service import Tutor


class Tutors:
    """Hands out a tutor for each learner, using the models their profile names (D32)."""

    def __init__(
        self,
        llm: StructuredLLM,
        tiers: TierModels,
        assignment: ProfileAssignment,
        researcher: Researcher | None = None,  # None: no citations (TECH_SPEC D33)
    ) -> None:
        self._llm, self._tiers, self._assignment = llm, tiers, assignment
        self._researcher = researcher

    def for_learner(self, learner_id: uuid.UUID | None, assigned: str | None = None) -> Tutor:
        profile = self._assignment.profile_for(learner_id, assigned)
        return Tutor(self._llm, TaskModels(profile, self._tiers), researcher=self._researcher)


def build_tutors(settings: Settings) -> Tutors:
    """Tutors on the configured provider, with every model call audited."""
    assignment = profile_assignment(settings.model_profile, settings.model_profile_trial)
    if settings.llm_provider == "fake":
        # Built here rather than in app/llm: the fake knows the tutor's schemas.
        llm = AuditedLLM(FakeTutorLLM(stream_delay=settings.fake_stream_delay), "fake")
        researcher = AuditedResearcher(FakeResearcher(), "fake") if settings.citations else None
        return Tutors(llm, TierModels("fake", "fake"), assignment, researcher)
    llm = AuditedLLM(build_llm(settings), settings.llm_provider)
    found = build_researcher(settings)
    researcher = None if isinstance(found, NoResearch) else AuditedResearcher(found, "web")
    return Tutors(llm, tier_models(settings), assignment, researcher)


def build_tutor(settings: Settings) -> Tutor:
    """A tutor on the default profile, for scripts with no learner (app.tutor.demo)."""
    return build_tutors(settings).for_learner(None)
