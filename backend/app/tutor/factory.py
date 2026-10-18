"""Builds tutors: one model connection, and a tutor per learner on that learner's profile,
metered against that learner's budget (review S1)."""

import uuid

from app.accounts.usage import MeteredLLM, MeteredResearcher, Payer, UsageMeter
from app.audit.llm import AuditedLLM, AuditedResearcher
from app.config import Settings
from app.domain import LearnerKind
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
        meter: UsageMeter | None = None,  # None: not metered (tests, scripts)
    ) -> None:
        self._llm, self._tiers, self._assignment = llm, tiers, assignment
        self._researcher, self._meter = researcher, meter

    def for_learner(
        self,
        learner_id: uuid.UUID | None,
        assigned: str | None = None,
        kind: LearnerKind = LearnerKind.ANONYMOUS,
        plan: str = "free",
    ) -> Tutor:
        profile = self._assignment.profile_for(learner_id, assigned)
        llm, researcher = self._llm, self._researcher
        if self._meter is not None:
            payer = Payer(learner_id, kind, plan, profile.name)
            llm = MeteredLLM(llm, self._meter, payer)
            if researcher is not None:
                researcher = MeteredResearcher(researcher, self._meter, payer)
        return Tutor(llm, TaskModels(profile, self._tiers), researcher=researcher)


def build_tutors(settings: Settings, meter: UsageMeter | None = None) -> Tutors:
    """Tutors on the configured provider, with every model call audited (and metered)."""
    assignment = profile_assignment(settings.model_profile, settings.model_profile_trial)
    if settings.llm_provider == "fake":
        # Built here rather than in app/llm: the fake knows the tutor's schemas.
        llm = AuditedLLM(FakeTutorLLM(stream_delay=settings.fake_stream_delay), "fake")
        researcher = AuditedResearcher(FakeResearcher(), "fake") if settings.citations else None
        return Tutors(llm, TierModels("fake", "fake"), assignment, researcher, meter)
    llm = AuditedLLM(build_llm(settings), settings.llm_provider)
    found = build_researcher(settings)
    researcher = None if isinstance(found, NoResearch) else AuditedResearcher(found, "web")
    return Tutors(llm, tier_models(settings), assignment, researcher, meter)


def build_tutor(settings: Settings) -> Tutor:
    """A tutor on the default profile, for scripts with no learner (app.tutor.demo)."""
    return build_tutors(settings).for_learner(None)
